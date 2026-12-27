"""The optional all-crossings policy must change the MILP and the reported resources together."""
import unittest

from models import model6_max_connectivity_then_routes as model6
from models import model7_max_min_then_routes as model7
from models.common.gateway_budgets import resource_universe
from pipelines.activation import gateway_requirements
from tests.builders import make_topology
from tests.test_12_transit_gateway_optimization import gp, make_annotations


def catalog(paths):
    topology = make_topology({10: (1,), 20: (3, 4, 5, 6, 7), 30: (8,), 40: (2,)})
    return make_annotations(topology, {(1, 8): paths})


class CrossingTests(unittest.TestCase):
    def test_transit_side_only_and_no_duplicate_when_gateway_has_both_roles(self):
        ann = catalog([(1, 3, 2, 4, 8), (1, 3, 7, 4, 2, 5, 6, 8), (1, 8)])
        before = gateway_requirements(ann, network_id=20)
        after = gateway_requirements(ann, network_id=20, all_crossings=True)
        self.assertEqual(list(before.values()), [(3, 4), (3, 6)])
        self.assertEqual(list(after.values()), [(3, 4), (3, 4, 5, 6)])
        self.assertEqual(set(before), set(after))
        old = resource_universe(ann, transit_network_id=20)
        new = resource_universe(ann, transit_network_id=20, all_crossings=True)
        self.assertEqual(new[1], {3, 4, 5, 6})
        self.assertEqual(old[2], new[2])

    @unittest.skipIf(gp is None, 'gurobipy unavailable')
    def test_reentry_consumes_extra_gateways_in_both_models(self):
        ann = catalog([(1, 3, 7, 4, 2, 5, 6, 8)])
        with gp.Env(params={'OutputFlag': 0, 'Threads': 1}) as env:
            for model in [model6, model7]:
                with self.subTest(model=model.__name__):
                    result = model.solve(ann, transit_network_id=20, env=env,
                                         all_crossings=True, gateway_budget_pcts=(50, 75, 100))
                    frame = result.to_frame()
                    self.assertTrue(frame.is_optimal.all())
                    self.assertEqual(frame.max_gateways.tolist(), [2, 3, 4])
                    self.assertEqual(frame.selected_routes.tolist(), [0, 0, 1])
                    self.assertEqual(frame.selected_gateway_nodes.iloc[-1], (3, 4, 5, 6))
                    self.assertEqual(frame.selected_keys.iloc[-1], 6)
                    old = model.solve(ann, transit_network_id=20, env=env).to_frame()
                    self.assertEqual(old.selected_gateway_nodes.item(), (3, 6))
                    self.assertEqual(old.selected_keys.item(), 6)
