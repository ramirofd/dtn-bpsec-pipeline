"""Maximize the common route floor, then the total number of eligible routes selected."""
from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from models.common.gateway_budgets import (
    GatewayOptimizationResult, ResourceOptimizationBindings, attach_resources, solve_resource_sweep,
)
from pipelines.catalogs import AnnotationCatalog

if TYPE_CHECKING:
    import gurobipy as gp


def build(
    model: gp.Model, annotations: AnnotationCatalog, *, transit_network_id: int,
    gateway_budget_pct: float = 100, key_budget_pct: float = 100,
    symmetric_keys: bool = False, max_gateways: int | None = None, all_crossings: bool = False,
) -> ResourceOptimizationBindings:
    """Allow multiple routes per pair, including routes sharing resources."""
    import gurobipy as gp
    from gurobipy import GRB

    bindings = attach_resources(
        model, annotations, transit_network_id=transit_network_id,
        gateway_budget_pct=gateway_budget_pct, key_budget_pct=key_budget_pct,
        symmetric_keys=symmetric_keys, max_gateways=max_gateways, all_crossings=all_crossings,
    )
    activation = bindings.activation
    candidates = annotations.routes.routes_by_pair
    eligible = activation.gateways_by_route
    upper = min((sum(ref in eligible for ref in refs) for refs in candidates.values()), default=0)
    floor = model.addVar(vtype=GRB.INTEGER, lb=0, ub=upper, name="min_routes_per_pair")
    for pair, refs in candidates.items():
        model.addConstr(
            gp.quicksum(activation.route_vars[ref] for ref in refs) >= floor,
            name=f"route_floor[{pair[0]}->{pair[1]}]",
        )
    # As in Model 6, the entire secondary reward is smaller than one floor unit.
    weight = 0.1 / max(1, len(eligible))
    routes = gp.quicksum(activation.route_vars[r] for r in eligible)
    model.setObjective(floor + weight * routes, GRB.MAXIMIZE)
    return bindings


def solve(
    annotations: AnnotationCatalog, *, transit_network_id: int,
    gateway_budget_pcts: Iterable[float] = (100,), key_budget_pcts: Iterable[float] = (100,),
    symmetric_keys: bool = False,
    gateway_budgets: Iterable[int] | None = None, env: gp.Env | None = None,
    all_crossings: bool = False,
) -> GatewayOptimizationResult:
    """Sweep both budgets. A single uncovered pair forces a zero floor."""
    return solve_resource_sweep(
        annotations, builder=build, model_name="max_min_then_routes", transit_network_id=transit_network_id,
        gateway_budget_pcts=gateway_budget_pcts, key_budget_pcts=key_budget_pcts,
        symmetric_keys=symmetric_keys, gateway_budgets=gateway_budgets, env=env,
        all_crossings=all_crossings,
    )
