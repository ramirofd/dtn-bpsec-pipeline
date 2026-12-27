"""Shared EbE budgets, sweep and reporting for transit gateway models."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_FLOOR
from numbers import Integral
from typing import TYPE_CHECKING

from models.common.twin_metrics import twin_metrics
from models.common.results import SolveOutcome, SweepPoint
from models.common.runner import OptimizationBindings, run_solver_sweep
from modules.domain import RouteRef
from modules.security.annotated_routes import AnnotatedRoute
from pipelines.activation import (
    attach_gateway_activation, build_route_trace, extract_gateway_solution, gateway_requirements,
    ActivationPlanner, ActivationProblem, GlobalActivationBindings, attach_global_activation, extract_solution,
)
from pipelines.catalogs import AnnotationCatalog
from pipelines.simulation import SecurityPlanningStage
from modules.security.planning import ConfiguredSecurityPolicy, EDGE_BY_EDGE_MODEL

if TYPE_CHECKING:
    import gurobipy as gp


def gateway_budget_points(budgets: Iterable[int] | None, total_gateways: int) -> tuple[SweepPoint, ...]:
    values = tuple(range(total_gateways + 1) if budgets is None else budgets)
    if not values or any(isinstance(value, bool) or not isinstance(value, Integral) or value < 0
                         for value in values):
        raise ValueError("gateway_budgets must contain nonnegative integers")
    return tuple(SweepPoint(gateway_budget=int(value)) for value in values)


def percentage_limit(value: float, total: int) -> int:
    """Floor a percentage without binary floating-point boundary errors."""
    try:
        percentage = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("budget percentages must be finite numbers in [0, 100]") from exc
    if isinstance(value, (bool, str)) or not percentage.is_finite() or not 0 <= percentage <= 100:
        raise ValueError("budget percentages must be finite numbers in [0, 100]")
    return int((percentage * total / 100).to_integral_value(rounding=ROUND_FLOOR))


@dataclass(frozen=True, slots=True)
class ResourceBudgetPoint:
    """A gateway sweep coordinate with a fixed key bound for this solver run."""

    gateway_budget_pct: float | None
    key_budget_pct: float
    gateway_budget: int
    key_budget: int

    @property
    def bound(self) -> int:
        return self.gateway_budget

    @property
    def kind(self) -> str:
        return "gateway_and_key_budgets"


def edge_by_edge_problem(annotations: AnnotationCatalog, *, symmetric_keys: bool = False) -> ActivationProblem:
    catalog = SecurityPlanningStage((ConfiguredSecurityPolicy("EDGE_BY_EDGE", EDGE_BY_EDGE_MODEL),)).build(annotations)
    return ActivationPlanner().build(catalog, policy_id="EDGE_BY_EDGE", symmetric_keys=symmetric_keys)


def resource_universe(annotations: AnnotationCatalog, *, transit_network_id: int,
                      symmetric_keys: bool = False, all_crossings: bool = False):
    """Return the EbE problem and fixed resource sets of eligible routes only."""
    problem = edge_by_edge_problem(annotations, symmetric_keys=symmetric_keys)
    requirements = gateway_requirements(annotations, network_id=transit_network_id, all_crossings=all_crossings)
    gateways = frozenset(node for nodes in requirements.values() for node in nodes)
    keys = frozenset(scope for ref in requirements for scope in problem.requirements[ref].required_key_scopes)
    return problem, gateways, keys


@dataclass(frozen=True, slots=True)
class ResourceOptimizationBindings(OptimizationBindings):
    key_activation: GlobalActivationBindings | None = None
    key_constraint: gp.Constr | None = None


def attach_resources(
    model: gp.Model, annotations: AnnotationCatalog, *, transit_network_id: int,
    gateway_budget_pct: float = 100, key_budget_pct: float = 100,
    symmetric_keys: bool = False, max_gateways: int | None = None, all_crossings: bool = False,
) -> ResourceOptimizationBindings:
    import gurobipy as gp

    problem, gateways, keys = resource_universe(
        annotations, transit_network_id=transit_network_id, symmetric_keys=symmetric_keys,
        all_crossings=all_crossings,
    )
    budget = percentage_limit(gateway_budget_pct, len(gateways))
    key_budget = percentage_limit(key_budget_pct, len(keys))
    if max_gateways is not None:
        budget = gateway_budget_points((max_gateways,), 0)[0].bound
    activation = attach_gateway_activation(model, annotations, network_id=transit_network_id, all_crossings=all_crossings)
    key_activation = attach_global_activation(
        model, problem, route_vars=activation.route_vars, exact_keys=True,
    )
    key_limit = model.addConstr(gp.quicksum(key_activation.key_vars.values()) <= key_budget,
                               name="max_provisioned_keys")
    limit = model.addConstr(gp.quicksum(activation.gateway_vars.values()) <= budget, name="max_active_gateways")
    model.Params.MIPGap = 0
    model.Params.MIPGapAbs = 0
    return ResourceOptimizationBindings(activation, limit, key_activation=key_activation, key_constraint=key_limit)


@dataclass(frozen=True, slots=True)
class GatewayOptimizationResult:
    """Model-specific table projection over shared outcomes and original artifacts."""

    annotations: AnnotationCatalog
    transit_network_id: int
    outcomes: tuple[SolveOutcome[Mapping[RouteRef, float], tuple[AnnotatedRoute, ...]], ...]
    optimization_model: str = "max_connectivity_then_routes"
    symmetric_keys: bool = False
    all_crossings: bool = False

    @property
    def traces(self) -> tuple[tuple[AnnotatedRoute, ...] | None, ...]:
        return tuple(outcome.trace for outcome in self.outcomes)

    def to_frame(self):
        """Count every requested pair; missing incumbents have absent metrics."""
        import pandas as pd

        rows = []
        problem, _, candidate_keys = resource_universe(
            self.annotations, transit_network_id=self.transit_network_id, symmetric_keys=self.symmetric_keys,
            all_crossings=self.all_crossings,
        )
        requirements = gateway_requirements(
            self.annotations, network_id=self.transit_network_id, all_crossings=self.all_crossings,
        )
        total_pairs = len(self.annotations.routes.scenario.pairs)
        candidate_gateways = {node for nodes in requirements.values() for node in nodes}
        for outcome in self.outcomes:
            trace = outcome.trace
            counts = Counter(route.ref.pair for route in trace) if trace is not None else None
            nodes = tuple(sorted({node for route in trace for node in requirements[route.ref]})) if trace is not None else None
            selected_keys = (frozenset(scope for route in trace
                             for scope in problem.requirements[route.ref].required_key_scopes)
                             if trace is not None else None)
            rows.append({
                "optimization_model": self.optimization_model,
                "transit_network_id": self.transit_network_id,
                "security_model": "EDGE_BY_EDGE",
                "symmetric_keys": self.symmetric_keys,
                "gateway_budget_pct": getattr(outcome.point, "gateway_budget_pct", None),
                "key_budget_pct": getattr(outcome.point, "key_budget_pct", 100.0),
                "max_gateways": outcome.point.gateway_budget,
                "max_keys": (outcome.point.key_budget if outcome.point.key_budget is not None else len(candidate_keys)),
                "candidate_keys": len(candidate_keys),
                "selected_keys": len(selected_keys) if selected_keys is not None else None,
                "selected_key_scopes": tuple(sorted(selected_keys, key=repr)) if selected_keys is not None else None,
                "used_keys_pct": (100 * len(selected_keys) / len(candidate_keys) if candidate_keys else float("nan")) if selected_keys is not None else None,
                "used_gateways_pct": (100 * len(nodes) / len(candidate_gateways) if candidate_gateways else float("nan")) if nodes is not None else None,
                "solver_status": outcome.solver_status,
                "has_solution": outcome.has_solution,
                "is_optimal": outcome.is_optimal,
                "objective_value": outcome.objective_value,
                "objective_bound": outcome.objective_bound,
                "mip_gap": outcome.mip_gap,
                "runtime_seconds": outcome.runtime_seconds,
                "num_variables": outcome.num_variables,
                "num_binary": outcome.num_binary,
                "num_integer_nonbinary": outcome.num_integer_nonbinary,
                "num_constraints": outcome.num_constraints,
                "num_nonzeros": outcome.num_nonzeros,
                "total_pairs": total_pairs,
                "reachable_pairs": len({ref.pair for ref in requirements}),
                "eligible_routes": len(requirements),
                "candidate_gateways": len(candidate_gateways),
                "ineligible_routes": len(self.annotations.by_route) - len(requirements),
                "selected_pairs": len(counts) if counts is not None else None,
                "min_routes_per_pair": (
                    min((counts[pair] for pair in self.annotations.routes.scenario.pairs), default=0)
                    if counts is not None else None
                ),
                "selected_routes": len(trace) if trace is not None else None,
                "selected_gateways": len(nodes) if nodes is not None else None,
                "selected_gateway_nodes": nodes,
                "achieved_connectivity_pct": (
                    (100 * len(counts) / total_pairs if total_pairs else 0.0)
                    if counts is not None else None
                ),
            })
        for row, trace in zip(rows, self.traces):
            if trace is not None:
                row.update(twin_metrics(self.annotations, (route.ref for route in trace)))
            else:
                row.update(dict.fromkeys(twin_metrics(self.annotations, ())))
        return pd.DataFrame(rows)


def solve_resource_sweep(
    annotations: AnnotationCatalog, *, builder, model_name: str, transit_network_id: int,
    gateway_budget_pcts: Iterable[float] = (100,), key_budget_pcts: Iterable[float] = (100,),
    symmetric_keys: bool = False,
    gateway_budgets: Iterable[int] | None = None, env: gp.Env | None = None,
    all_crossings: bool = False,
) -> GatewayOptimizationResult:
    _, nodes, keys = resource_universe(
        annotations, transit_network_id=transit_network_id, symmetric_keys=symmetric_keys,
        all_crossings=all_crossings,
    )
    gateway_pcts, key_pcts = tuple(gateway_budget_pcts), tuple(key_budget_pcts)
    if not gateway_pcts or not key_pcts:
        raise ValueError("percentage sweeps must not be empty")
    gateway_limits = tuple(percentage_limit(value, len(nodes)) for value in gateway_pcts)
    key_limits = tuple(percentage_limit(value, len(keys)) for value in key_pcts)
    if gateway_budgets is not None:
        if gateway_pcts != (100,):
            raise ValueError("choose gateway_budgets or gateway_budget_pcts, not both")
        gateway_limits = tuple(point.bound for point in gateway_budget_points(gateway_budgets, len(nodes)))
        gateway_pcts = (None,) * len(gateway_limits)

    def extract(bindings):
        # Validate the solver key union as well as the gateway union.
        extract_solution(bindings.key_activation)
        solution = extract_gateway_solution(bindings.activation)
        return solution, build_route_trace(annotations, solution)

    outcomes = []
    for key_pct, key_limit in zip(key_pcts, key_limits):
        points = tuple(ResourceBudgetPoint(
            float(gateway_pct) if gateway_pct is not None else None, float(key_pct), gateway_limit, key_limit,
        ) for gateway_pct, gateway_limit in zip(gateway_pcts, gateway_limits))
        outcomes.extend(run_solver_sweep(
            name=model_name,
            build=lambda model: builder(model, annotations, transit_network_id=transit_network_id,
                                      key_budget_pct=key_pct, symmetric_keys=symmetric_keys,
                                      **({"all_crossings": True} if all_crossings else {})),
            extract=extract, points=points, env=env,
        ))
    return GatewayOptimizationResult(annotations, int(transit_network_id), tuple(outcomes),
                                     optimization_model=model_name, symmetric_keys=symmetric_keys,
                                     all_crossings=all_crossings)
