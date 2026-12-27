"""Check the common route floor independently of the MILP."""
from itertools import product
import unittest

from models import model7_max_min_then_routes as model7
from tests.builders import make_topology
from tests.test_12_transit_gateway_optimization import gp, make_annotations


@unittest.skipIf(gp is None, "gurobipy unavailable")
class RouteFloorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = gp.Env(empty=True)
        cls.addClassCleanup(cls.env.dispose)
        cls.env.setParam("OutputFlag", 0)
        try:
            cls.env.start()
        except gp.GurobiError as error:
            raise unittest.SkipTest(f"Gurobi license unavailable: {error}")

    def test_shared_resources_and_unequal_candidate_counts(self):
        topology = make_topology({10: (1,), 11: (2,), 20: (3, 4, 5, 6), 30: (8,)})
        paths = {
            (1, 8): [(1, 3, 4, 8), (1, 5, 6, 8), (1, 3, 6, 8)],
            (2, 8): [(2, 3, 4, 8), (2, 5, 6, 8)],
        }
        # Each path uses both satellite gateways, a source group key,
        # an ingress node key and the shared egress group key.
        candidates = [path for group in paths.values() for path in group]
        feasible = []
        for mask in product((False, True), repeat=len(candidates)):
            chosen = [path for path, use in zip(candidates, mask) if use]
            gateways = {node for path in chosen for node in path[1:3]}
            keys = {key for src, ingress, _, _ in chosen
                    for key in (("source", src), ("ingress", ingress), ("exit", 8))}
            floor = min(sum(path in chosen for path in group) for group in paths.values())
            feasible.append((len(gateways), len(keys), floor, len(chosen)))

        result = model7.solve(make_annotations(topology, paths), transit_network_id=20,
                              gateway_budgets=(4, 2, 0, 3, 4), key_budget_pcts=(100, 80, 60), env=self.env)
        frame = result.to_frame()
        self.assertEqual(set(frame.min_routes_per_pair), {0, 1, 2})
        for row in frame.itertuples():
            expected, routes = max((f, r) for g, k, f, r in feasible if g <= row.max_gateways and k <= row.max_keys)
            self.assertTrue(row.is_optimal)
            self.assertAlmostEqual(row.objective_value, expected + 0.1 * routes / len(candidates))
            self.assertEqual(row.selected_routes, routes)
            self.assertEqual(row.min_routes_per_pair, expected)
            self.assertLessEqual(row.selected_keys, row.max_keys)
            self.assertLessEqual(row.selected_gateways, row.max_gateways)

    def test_missing_or_ineligible_pair_forces_zero(self):
        topology = make_topology({10: (1,), 20: (3,), 30: (8,), 40: (9,)})
        for candidates in ([], [(1, 9)]):
            with self.subTest(candidates=candidates):
                annotations = make_annotations(topology, {(1, 8): [(1, 3, 8)], (1, 9): candidates})
                row = model7.solve(annotations, transit_network_id=20, env=self.env).to_frame().iloc[0]
                self.assertEqual(row.total_pairs, 2)
                self.assertAlmostEqual(row.objective_value, 0.1)
                self.assertEqual(row.selected_routes, 1)
                self.assertEqual(row.min_routes_per_pair, 0)
