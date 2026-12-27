from __future__ import annotations

import itertools
import unittest
from dataclasses import replace

try:
    import gurobipy as gp
except ImportError:
    gp = None

from models import model6_max_connectivity_then_routes as model6
from models.common.results import SweepPoint
from models.common.gateway_budgets import gateway_budget_points
from modules.domain import RouteRef
from pipelines.activation import (
    attach_gateway_activation, build_route_trace, extract_gateway_solution, gateway_requirements,
)
from pipelines.simulation import RouteAnnotationStage
from tests.builders import make_contact, make_route, make_route_catalog, make_topology


def make_annotations(topology, paths_by_pair):
    """Stop at the existing annotation stage: no protection policy is created."""
    routes = make_route_catalog(
        topology=topology, pairs=tuple(paths_by_pair),
        routes_by_pair={pair: tuple(make_route(make_contact(src, dst) for src, dst in zip(path, path[1:]))
                                   for path in paths)
                        for pair, paths in paths_by_pair.items()},
    )
    return RouteAnnotationStage().annotate(routes)


def gateway_catalog():
    return make_annotations(make_topology({10: (1, 2), 20: (3, 4, 5, 6, 7), 30: (8, 9, 10), 40: (11,)}), {
        (1, 8): [(1, 3, 7, 4, 8), (1, 5, 7, 6, 8), (1, 8), (1, 3, 11, 4, 8)],
        (2, 9): [(2, 3, 7, 4, 9)],
        (8, 1): [(8, 4, 7, 3, 1)],
        (2, 8): [(2, 5, 6, 8)],
        (1, 9): [(1, 3, 9)],
        (2, 10): [],
        (1, 2): [(1, 3, 2)],
        (3, 8): [(3, 4, 8)],
    })


def with_stored_bdt(annotations, values):
    """Change only catalog metadata; contacts still produce their original BDT."""
    routes = replace(annotations.routes, by_id={
        ref: replace(candidate, best_delivery_time=values.get(ref, candidate.best_delivery_time))
        for ref, candidate in annotations.routes.by_id.items()
    })
    return replace(annotations, routes=routes)


class GatewayPlanningTests(unittest.TestCase):
    def setUp(self):
        self.annotations = gateway_catalog()

    def test_requirements_reuse_references_without_filtering_catalog_or_demands(self):
        requirements = gateway_requirements(self.annotations, network_id=20)
        self.assertEqual(requirements[RouteRef((1, 8), 1)], (3, 4))
        self.assertEqual(requirements[RouteRef((8, 1), 1)], (4, 3))
        self.assertEqual(requirements[RouteRef((1, 9), 1)], (3, 3))
        self.assertEqual(requirements[RouteRef((1, 2), 1)], (3, 3))  # same external domain
        self.assertEqual(requirements[RouteRef((1, 8), 4)], (3, 4))  # extra domain/re-entry
        self.assertNotIn(RouteRef((1, 8), 3), requirements)  # bypass
        self.assertNotIn(RouteRef((3, 8), 1), requirements)  # endpoint inside transit network
        self.assertEqual(len(self.annotations.routes.scenario.pairs), 8)
        self.assertEqual(self.annotations.routes.routes_by_pair[(2, 10)], ())
        with self.assertRaises(TypeError):
            requirements[RouteRef((1, 8), 1)] = (4, 3)

    def test_any_network_can_be_queried_without_security_plans(self):
        self.assertEqual(gateway_requirements(self.annotations, network_id=40), {RouteRef((1, 8), 4): (11, 11)})
        reordered = replace(self.annotations, by_route=dict(reversed(list(self.annotations.by_route.items()))))
        self.assertEqual(gateway_requirements(reordered, network_id=20), gateway_requirements(self.annotations, network_id=20))
        self.assertEqual(self.annotations.network_gateways(40)[RouteRef((1, 8), 1)], (None, None))

    def test_route_trace_reuses_original_annotations_and_rejects_invalid_values(self):
        values = dict.fromkeys(self.annotations.by_route, 0.0)
        ref = RouteRef((1, 8), 1)
        values[ref] = 1.0
        trace = build_route_trace(self.annotations, values)
        self.assertEqual(len(trace), 1)
        self.assertIs(trace[0], self.annotations.by_route[ref])
        for invalid in (float("nan"), float("inf"), 0.3, 1.1):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                build_route_trace(self.annotations, {**values, ref: invalid})
        with self.assertRaisesRegex(ValueError, "route references"):
            build_route_trace(self.annotations, {})

    def test_gateway_budgets_are_distinct_from_key_budgets_and_coverage_targets(self):
        points = gateway_budget_points(None, 2)
        self.assertEqual(tuple(point.bound for point in points), (0, 1, 2))
        self.assertTrue(all(point.kind == "gateways" and point.key_budget is None for point in points))
        for invalid in ((), (-1,), (0.5,), (True,), (float("nan"),), (float("inf"),), ("2",)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                gateway_budget_points(invalid, 2)
        for kwargs in ({"key_budget": 1}, {"required_pairs": 1}, {"target_connectivity_pct": 50}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                SweepPoint(gateway_budget=2, **kwargs)


@unittest.skipIf(gp is None, "optional gurobipy dependency is not installed")
class GatewayMILPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = gp.Env(empty=True)
        cls.env.setParam("OutputFlag", 0)
        try:
            cls.env.start()
        except gp.GurobiError as error:
            cls.env.dispose()
            raise unittest.SkipTest(f"Gurobi license unavailable: {error}")
        cls.addClassCleanup(cls.env.dispose)

    def test_milp_matches_independent_enumeration_for_every_budget(self):
        original = gateway_catalog()
        annotations = with_stored_bdt(original, {
            ref: index * 1.25 for index, ref in enumerate(original.routes.by_id, start=1)
        })
        # Oracle uses raw contacts/topology rather than the new gateway query,
        # activation incidences, or the solver's selected routes.
        topology = annotations.routes.scenario.topology
        alternatives = []
        for ref, candidate in annotations.routes.by_id.items():
            if 20 in (topology[ref.pair[0]], topology[ref.pair[1]]):
                continue
            entries = [contact.to for contact in candidate.contacts
                       if topology[contact.frm] != 20 and topology[contact.to] == 20]
            exits = [contact.frm for contact in candidate.contacts
                     if topology[contact.frm] == 20 and topology[contact.to] != 20]
            if entries and exits:
                alternatives.append((ref.pair, {entries[0], exits[-1]}))
        enumerated = []
        for mask in itertools.product((False, True), repeat=len(alternatives)):
            chosen = [route for route, take in zip(alternatives, mask) if take]
            nodes = set().union(*(gateways for _, gateways in chosen))
            pairs = {pair for pair, _ in chosen}
            enumerated.append((len(pairs), len(nodes), len(chosen)))
        optimization = model6.solve(annotations, transit_network_id=20, gateway_budgets=range(5), env=self.env)
        self.assertIs(optimization.annotations, annotations)
        self.assertEqual(optimization.to_frame().selected_pairs.tolist(), [0, 2, 5, 5, 6])
        for outcome in optimization.outcomes:
            budget = outcome.point.gateway_budget
            expected, routes = max((p, r) for p, n, r in enumerated if n <= budget)
            self.assertTrue(outcome.is_optimal)
            self.assertAlmostEqual(outcome.objective_value, expected + 0.1 * routes / len(alternatives))
            self.assertEqual(len({route.ref.pair for route in outcome.trace}), expected)
            self.assertEqual(len(outcome.trace), routes)
            self.assertEqual(build_route_trace(annotations, outcome.solution), outcome.trace)
            for route in outcome.trace:
                self.assertIs(route, annotations.by_route[route.ref])
        frame = optimization.to_frame()
        self.assertTrue((frame.total_pairs == 8).all())
        self.assertTrue(frame.selected_gateways.le(frame.max_gateways).all())
        for row in frame.itertuples():
            expected = max(pairs for pairs, nodes, _ in enumerated if nodes <= row.max_gateways)
            self.assertEqual(row.selected_pairs, expected)
        self.assertNotIn('mean_bdt', frame)
        self.assertNotIn('total_bdt', frame)
        self.assertAlmostEqual(frame.iloc[-1].achieved_connectivity_pct, 75.0)
        other = model6.solve(annotations, transit_network_id=40, gateway_budgets=(0, 1), env=self.env)
        self.assertEqual(other.to_frame().selected_pairs.tolist(), [0, 1])
        self.assertEqual(other.to_frame().iloc[-1].selected_gateway_nodes, (11,))
        self.assertEqual(model6.solve(annotations, transit_network_id=20, gateway_budgets=(100,), env=self.env).to_frame().iloc[0].selected_pairs, 6)

    def test_gateway_activation_is_objective_free_and_shared_across_route_roles(self):
        annotations = gateway_catalog()
        with gp.Model(env=self.env) as solver:
            benefit = solver.addVar(lb=0, ub=1)
            solver.setObjective(7 * benefit + 3, gp.GRB.MAXIMIZE)
            bindings = attach_gateway_activation(solver, annotations, network_id=20)
            selected = {RouteRef((1, 8), 1), RouteRef((8, 1), 1), RouteRef((1, 9), 1)}
            for ref, var in bindings.route_vars.items():
                solver.addConstr(var == int(ref in selected))
            solver.optimize()
            self.assertEqual(solver.ObjVal, 10)
            self.assertEqual(solver.ModelSense, gp.GRB.MAXIMIZE)
            self.assertEqual({node for node, var in bindings.gateway_vars.items() if var.X > 0.5}, {3, 4})
            values = extract_gateway_solution(bindings)
        self.assertEqual({route.ref for route in build_route_trace(annotations, values)}, selected)
        with self.assertRaises(TypeError):
            values[RouteRef((1, 8), 1)] = 0

    def test_reentry_counts_only_first_and_last_gateway(self):
        annotations = make_annotations(make_topology({10: (1,), 20: (3, 4, 5, 6), 30: (8,), 40: (11,)}),
                                       {(1, 8): [(1, 3, 5, 11, 6, 4, 8)]})
        result = model6.solve(annotations, transit_network_id=20, gateway_budgets=(1, 2), env=self.env)
        self.assertEqual(result.to_frame().selected_pairs.tolist(), [0, 1])
        self.assertEqual(result.to_frame().iloc[-1].selected_gateway_nodes, (3, 4))

    def test_builder_composes_shared_bindings_with_coverage_and_route_reward(self):
        from models.common.runner import OptimizationBindings

        annotations = gateway_catalog()
        with gp.Model(env=self.env) as solver:
            bindings = model6.build(solver, annotations, transit_network_id=20, max_gateways=2)
            self.assertIsInstance(bindings, OptimizationBindings)
            self.assertIs(bindings.activation.annotations, annotations)
            solver.update()
            self.assertEqual(solver.NumVars, len(annotations.by_route) + len(annotations.routes.scenario.pairs)
                             + 4 + len(bindings.key_activation.key_vars))
            self.assertEqual(solver.NumBinVars, solver.NumVars)
            self.assertEqual(solver.NumObj, 1)
            self.assertEqual(solver.ModelSense, gp.GRB.MAXIMIZE)
            eligible = bindings.activation.gateways_by_route
            for ref, var in bindings.activation.route_vars.items():
                self.assertAlmostEqual(var.Obj, 0.1 / len(eligible) if ref in eligible else 0)
            self.assertTrue(all(var.Obj == 0 for var in (
                *bindings.activation.gateway_vars.values(), *bindings.key_activation.key_vars.values())))
            with self.assertRaisesRegex(ValueError, "no feasible solution"):
                extract_gateway_solution(bindings.activation)
            solver.optimize()
            self.assertAlmostEqual(solver.ObjVal, 5 + 0.1 * 6 / len(eligible))
            for ref in (RouteRef((1, 8), 3), RouteRef((3, 8), 1)):
                self.assertEqual(bindings.activation.route_vars[ref].UB, 0)
            solution = extract_gateway_solution(bindings.activation)
        trace = build_route_trace(annotations, solution)
        self.assertEqual(len({route.ref.pair for route in trace}), 5)
        self.assertEqual(len(trace), 6)  # two eligible routes for (1, 8) share gateways

    def test_coverage_with_decreasing_and_repeated_budgets(self):
        annotations = make_annotations(make_topology({10: (1, 2), 20: (3, 4, 5, 6), 30: (8, 9)}), {
            (1, 8): [(1, 3, 4, 8), (1, 5, 6, 8)],
            (2, 9): [(2, 3, 4, 9)],
        })
        slow, fast, other = RouteRef((1, 8), 1), RouteRef((1, 8), 2), RouteRef((2, 9), 1)
        annotations = with_stored_bdt(annotations, {slow: 100_000_000.25, fast: 1.5, other: 2.25})
        # Decreasing/repeated budgets must not inherit a previous optimum.
        result = model6.solve(annotations, transit_network_id=20, gateway_budgets=(2, 4, 0, 2), env=self.env)
        frame = result.to_frame()
        self.assertEqual(frame.selected_pairs.tolist(), [2, 2, 0, 2])
        for index in (0, 3):
            self.assertEqual({route.ref for route in result.outcomes[index].trace}, {slow, other})
        self.assertEqual(result.outcomes[2].trace, ())
        self.assertTrue(frame.is_optimal.all())

    def test_latency_changes_do_not_change_coverage_objective(self):
        annotations = make_annotations(make_topology({10: (1, 2), 20: (3, 4), 30: (8, 9)}), {
            (1, 8): [(1, 3, 8), (1, 4, 8)],
            (2, 9): [(2, 3, 9), (2, 4, 9)],
        })
        annotations = with_stored_bdt(annotations, {
            RouteRef((1, 8), 1): 1, RouteRef((1, 8), 2): 5,
            RouteRef((2, 9), 1): 20, RouteRef((2, 9), 2): 7,
        })
        result = model6.solve(annotations, transit_network_id=20, gateway_budgets=(1, 2), env=self.env)
        self.assertEqual(result.to_frame().selected_pairs.tolist(), [2, 2])
        changed = with_stored_bdt(annotations, {ref: 1000000 for ref in annotations.routes.by_id})
        other = model6.solve(changed, transit_network_id=20, gateway_budgets=(1, 2), env=self.env)
        self.assertEqual(other.to_frame().selected_pairs.tolist(), [2, 2])
        self.assertEqual(result.to_frame().selected_gateway_nodes.tolist(),
                         other.to_frame().selected_gateway_nodes.tolist())

    def test_stored_bdt_is_not_required_by_optimizer(self):
        for value in (float('nan'), float('inf'), -float('inf')):
            with self.subTest(value=value):
                annotations = with_stored_bdt(gateway_catalog(), {RouteRef((1, 8), 1): value})
                result = model6.solve(annotations, transit_network_id=20, env=self.env)
                self.assertTrue(result.outcomes[0].is_optimal)
                self.assertEqual(result.to_frame().iloc[0].selected_pairs, 6)

    def test_missing_incumbents_keep_absent_metrics_and_borrowed_environment(self):
        from models.common.runner import run_solver_sweep

        annotations = gateway_catalog()
        def contradictory(solver):
            bindings = model6.build(solver, annotations, transit_network_id=20)
            solver.addConstr(bindings.activation.route_vars[RouteRef((1, 8), 1)] == 1)
            return bindings
        def extract(bindings):
            self.fail("infeasible models must not be extracted")
        outcomes = run_solver_sweep(name="impossible_gateway_budget", build=contradictory, extract=extract,
                                    points=gateway_budget_points((1,), 4), env=self.env)
        self.assertEqual(outcomes[0].solver_status, gp.GRB.INFEASIBLE)
        self.assertFalse(outcomes[0].has_solution)
        frame = model6.GatewayOptimizationResult(annotations, 20, outcomes).to_frame()
        self.assertTrue(frame[["selected_pairs", "selected_routes", "selected_gateways", "achieved_connectivity_pct",
                               "selected_keys"]].isna().all().all())
        with gp.Model(env=self.env) as solver:
            solver.optimize()
            self.assertEqual(solver.Status, gp.GRB.OPTIMAL)

    def test_empty_and_unreachable_demands_stay_in_denominator(self):
        topology = make_topology({10: (1,), 20: (2,), 30: (3,)})
        for paths in ({}, {(1, 3): []}, {(1, 3): [(1, 3)]}, {(2, 3): [(2, 3)]}):
            with self.subTest(paths=paths):
                annotations = make_annotations(topology, paths)
                optimization = model6.solve(annotations, transit_network_id=20, env=self.env)
                outcome = optimization.outcomes[0]
                self.assertTrue(outcome.is_optimal)
                self.assertEqual(outcome.objective_value, 0)
                self.assertEqual(outcome.trace, ())
                self.assertEqual(optimization.to_frame().iloc[0].total_pairs, len(paths))
                self.assertEqual(optimization.to_frame().iloc[0].selected_keys, 0)


if __name__ == "__main__":
    unittest.main()
