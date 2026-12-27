"""Model 7 prioritizes the floor even when both options cover every pair."""
import unittest

from models import model7_max_min_then_routes as model7
from pipelines.simulation import RouteAnnotationStage
from tests.builders import make_contact, make_route, make_route_catalog, make_topology
from tests.test_12_transit_gateway_optimization import gp, make_annotations
from tests.test_16_twin_metrics import fixture


@unittest.skipIf(gp is None, "gurobipy unavailable")
class FloorThenRoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = gp.Env(empty=True)
        cls.addClassCleanup(cls.env.dispose)
        cls.env.setParam("OutputFlag", 0)
        cls.env.setParam("Threads", 2)
        try:
            cls.env.start()
        except gp.GurobiError as error:
            raise unittest.SkipTest(str(error))

    def test_floor_before_total_even_with_full_coverage(self):
        topology = make_topology({10: (1,), 11: (2,), 20: (3, 4, 5), 30: (8,)})
        # Gateways offer (8,1), (2,2) or (3,2) temporal routes respectively.
        pairs = ((1, 8), (2, 8))
        routes = {
            pair: tuple(make_route([make_contact(pair[0], gateway), make_contact(gateway, 8, start=t)])
                        for gateway, count in enumerate(counts, 3) for t in range(count))
            for pair, counts in zip(pairs, ((8, 2, 3), (1, 2, 2)))
        }
        ann = RouteAnnotationStage().annotate(make_route_catalog(
            topology=topology, pairs=pairs, routes_by_pair=routes))
        row = model7.solve(ann, transit_network_id=20, env=self.env, gateway_budgets=(1,)).to_frame().iloc[0]
        self.assertTrue(row.is_optimal)
        self.assertEqual((row.min_routes_per_pair, row.selected_routes), (2, 5))
        self.assertAlmostEqual(row.objective_value, 2 + 0.1 * 5 / 18)
        self.assertEqual(row.extra_twins, 3)

    def test_missing_pair_still_maximizes_routes(self):
        frame = model7.solve(fixture(), transit_network_id=20, env=self.env,
                             gateway_budgets=(0, 1, 2)).to_frame()
        self.assertEqual(frame.min_routes_per_pair.tolist(), [0, 0, 0])
        self.assertEqual(frame.selected_routes.tolist(), [0, 4, 6])
        self.assertAlmostEqual(frame.iloc[-1].objective_value, 0.1)

    def test_empty_catalog(self):
        ann = make_annotations(make_topology({10: (1,), 20: (3,), 30: (8,)}), {(1, 8): []})
        row = model7.solve(ann, transit_network_id=20, env=self.env).to_frame().iloc[0]
        self.assertEqual(row.objective_value, 0)
        self.assertEqual(row.selected_routes, 0)
