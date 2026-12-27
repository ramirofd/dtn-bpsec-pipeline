"""Compare the weighted MILP to exhaustive lexicographic selection."""
import itertools
import unittest

from models import model6_max_connectivity_then_routes as model6
from tests.builders import make_contact, make_route, make_route_catalog, make_topology
from tests.test_12_transit_gateway_optimization import gp, make_annotations
from tests.test_16_twin_metrics import fixture
from pipelines.simulation import RouteAnnotationStage


@unittest.skipIf(gp is None, "gurobipy unavailable")
class ConnectivityThenRoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = gp.Env(empty=True)
        cls.addClassCleanup(cls.env.dispose)
        cls.env.setParam("OutputFlag", 0)
        try:
            cls.env.start()
        except gp.GurobiError as error:
            raise unittest.SkipTest(str(error))

    def test_sweep_against_all_temporal_subsets(self):
        ann = fixture()
        # Six eligible routes, including two contacts for the same path.
        paths = [(10, 3, 30), (10, 3, 30), (10, 4, 30),
                 (11, 3, 30), (11, 4, 30), (30, 3, 10)]
        for symmetric in (False, True):
            feasible = []
            for mask in itertools.product((False, True), repeat=len(paths)):
                chosen = [p for p, take in zip(paths, mask) if take]
                gateways = {g for s, g, d in chosen}
                keys = {key for s, g, d in chosen for key in ((s, 20), (20, d))}
                if symmetric:
                    keys = {tuple(sorted(key)) for key in keys}
                pairs = {(s, d) for s, g, d in chosen}
                feasible.append((len(gateways), len(keys), len(pairs), len(chosen)))
            opts = dict(transit_network_id=20, env=self.env, symmetric_keys=symmetric,
                        gateway_budget_pcts=(100, 0, 50), key_budget_pcts=(100, 80, 50, 0))
            frame = model6.solve(ann, **opts).to_frame()
            for row in frame.itertuples():
                best = max((n, r) for g, k, n, r in feasible if g <= row.max_gateways and k <= row.max_keys)
                self.assertTrue(row.is_optimal)
                self.assertEqual((row.selected_pairs, row.selected_routes), best)
                self.assertAlmostEqual(row.objective_value, best[0] + 0.1 * best[1] / len(paths))
            self.assertEqual(frame.iloc[2].selected_routes, 4)
            self.assertEqual(frame.iloc[2].extra_twins, 1)
            self.assertEqual(frame.iloc[2].selected_gateways, 1)

    def test_many_alternatives_never_outweigh_one_more_pair(self):
        topology = make_topology({10: (1,), 11: (2,), 20: (3, 4), 30: (8,)})
        # With just one gateway, choose 12 routes for one pair or two for two pairs.
        def via(src, gateway, start):
            return make_route([make_contact(src, gateway), make_contact(gateway, 8, start=start)])

        pairs = ((1, 8), (2, 8))
        ann = RouteAnnotationStage().annotate(make_route_catalog(
            topology=topology, pairs=pairs, routes_by_pair={
                pairs[0]: tuple(via(1, 3, t) for t in range(12)) + (via(1, 4, 0),),
                pairs[1]: (via(2, 4, 0),),
            }))
        frame = model6.solve(ann, transit_network_id=20, env=self.env, gateway_budgets=(1, 2)).to_frame()
        self.assertEqual(frame.selected_pairs.tolist(), [2, 2])
        self.assertEqual(frame.selected_routes.tolist(), [2, 14])

    def test_no_eligible_routes(self):
        ann = make_annotations(make_topology({10: (1,), 20: (3,), 30: (8,)}), {(1, 8): []})
        row = model6.solve(ann, transit_network_id=20, env=self.env).to_frame().iloc[0]
        self.assertEqual(row.objective_value, 0)
        self.assertEqual(row.selected_routes, 0)
