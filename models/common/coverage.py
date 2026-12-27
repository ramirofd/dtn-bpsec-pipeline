"""Reusable pair-coverage definitions, independent of coverage targets."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Mapping

from modules.domain import NodePair, RouteRef
from pipelines.activation import GlobalActivationBindings

if TYPE_CHECKING:
    import gurobipy as gp


@dataclass(frozen=True, slots=True)
class PairCoverageBindings:
    pair_vars: Mapping[NodePair, gp.Var]
    route_implies_pair: Mapping[RouteRef, gp.Constr]
    pair_has_route: Mapping[NodePair, gp.Constr]

    @property
    def covered_pair_count(self) -> gp.LinExpr:
        import gurobipy as gp
        return gp.quicksum(self.pair_vars.values())


def attach_pair_coverage(activation: GlobalActivationBindings) -> PairCoverageBindings:
    """Define pair activation iff at least one candidate route is selected.

    The problem retains pairs with no candidates; their variables are zero.
    This function neither requires coverage nor chooses an objective.
    """
    return attach_route_pair_coverage(
        activation.model, activation.problem.routes_by_pair, activation.route_vars,
    )


def attach_route_pair_coverage(
    model: gp.Model,
    routes_by_pair: Mapping[NodePair, tuple[RouteRef, ...]],
    route_vars: Mapping[RouteRef, gp.Var],
) -> PairCoverageBindings:
    """Define exact pair coverage from route variables, without requiring keys.

    Keep requested pairs with no eligible routes in ``routes_by_pair``; their
    coverage variables are forced to zero. The caller owns all route variables.
    """
    import gurobipy as gp
    from gurobipy import GRB

    refs = [ref for pair, candidates in routes_by_pair.items() for ref in candidates]
    if len(refs) != len(set(refs)) or set(refs) != set(route_vars):
        raise ValueError("pair coverage must index each route variable exactly once")
    if any(ref.pair != pair for pair, candidates in routes_by_pair.items() for ref in candidates):
        raise ValueError("pair coverage route references must match their pair")
    pairs = {
        pair: model.addVar(vtype=GRB.BINARY, name=f"pair[{pair[0]}->{pair[1]}]")
        for pair in routes_by_pair
    }
    implications = {
        ref: model.addConstr(var <= pairs[ref.pair], name=f"route_implies_pair[{ref}]")
        for ref, var in route_vars.items()
    }
    usage = {
        pair: model.addConstr(
            pairs[pair] <= gp.quicksum(route_vars[ref] for ref in refs),
            name=f"pair_has_route[{pair[0]}->{pair[1]}]",
        )
        for pair, refs in routes_by_pair.items()
    }
    return PairCoverageBindings(
        MappingProxyType(pairs), MappingProxyType(implications), MappingProxyType(usage),
    )


def require_full_coverage(activation: GlobalActivationBindings) -> Mapping[NodePair, gp.Constr]:
    """Require one route per pair without introducing unnecessary pair variables."""
    import gurobipy as gp

    return MappingProxyType({
        pair: activation.model.addConstr(
            gp.quicksum(activation.route_vars[ref] for ref in refs) >= 1,
            name=f"pair_has_at_least_one_route[{pair[0]}->{pair[1]}]",
        )
        for pair, refs in activation.problem.routes_by_pair.items()
    })
