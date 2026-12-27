"""Maximize pair coverage first and selected temporal routes second."""
from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from models.common.coverage import attach_route_pair_coverage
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
    """All route rewards combined are worth at most one tenth of a pair."""
    import gurobipy as gp
    from gurobipy import GRB

    bindings = attach_resources(
        model, annotations, transit_network_id=transit_network_id,
        gateway_budget_pct=gateway_budget_pct, key_budget_pct=key_budget_pct,
        symmetric_keys=symmetric_keys, max_gateways=max_gateways, all_crossings=all_crossings,
    )
    activation = bindings.activation
    coverage = attach_route_pair_coverage(model, annotations.routes.routes_by_pair, activation.route_vars)
    eligible = activation.gateways_by_route
    weight = 0.1 / max(1, len(eligible))
    routes = gp.quicksum(activation.route_vars[r] for r in eligible)
    model.setObjective(coverage.covered_pair_count + weight * routes, GRB.MAXIMIZE)
    return bindings


def solve(
    annotations: AnnotationCatalog, *, transit_network_id: int,
    gateway_budget_pcts: Iterable[float] = (100,), key_budget_pcts: Iterable[float] = (100,),
    symmetric_keys: bool = False,
    gateway_budgets: Iterable[int] | None = None, env: gp.Env | None = None,
    all_crossings: bool = False,
) -> GatewayOptimizationResult:
    """Optimize pair coverage and route count under both EbE budgets.

    Equal coverage allows different pairs and resource unions. Routes using
    spare budget are eligible too. No path-based tie-break is applied.
    """
    return solve_resource_sweep(
        annotations, builder=build, model_name="max_connectivity_then_routes",
        transit_network_id=transit_network_id,
        gateway_budget_pcts=gateway_budget_pcts, key_budget_pcts=key_budget_pcts,
        symmetric_keys=symmetric_keys, gateway_budgets=gateway_budgets, env=env,
        all_crossings=all_crossings,
    )
