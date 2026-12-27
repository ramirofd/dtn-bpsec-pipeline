"""Check original MILP dimensions recorded before varying the resource budgets."""
import unittest

from models import model6_max_connectivity_then_routes as model6
from models import model7_max_min_then_routes as model7
from tests.test_12_transit_gateway_optimization import gp
from tests.test_18_all_crossings import catalog


@unittest.skipIf(gp is None, "gurobipy unavailable")
class ResourceModelStatsTests(unittest.TestCase):
    def test_resource_dimensions_and_runtime_are_reported_per_point(self):
        # One route, four gateways, six scopes, one pair. The pair variable
        # in M6 is replaced by the integer route floor in M7.
        ann = catalog([(1, 3, 7, 4, 2, 5, 6, 8)])
        with gp.Env(params={"OutputFlag": 0, "Threads": 1}) as env:
            for model, binary, rows, nonzeros in ((model6, 12, 19, 49), (model7, 11, 18, 47)):
                with self.subTest(model=model.__name__):
                    result = model.solve(
                        ann, transit_network_id=20, env=env, all_crossings=True,
                        gateway_budget_pcts=(50, 100), key_budget_pcts=(50, 100),
                    )
                    frame = result.to_frame()
                    self.assertEqual(len(frame), 4)
                    self.assertTrue(frame.num_variables.eq(12).all())
                    self.assertTrue(frame.num_binary.eq(binary).all())
                    self.assertTrue(frame.num_integer_nonbinary.eq(12 - binary).all())
                    self.assertTrue(frame.num_constraints.eq(rows).all())
                    self.assertTrue(frame.num_nonzeros.eq(nonzeros).all())
                    self.assertTrue(frame.runtime_seconds.ge(0).all())
                    self.assertEqual(frame.runtime_seconds.tolist(), [o.runtime_seconds for o in result.outcomes])
                    self.assertTrue(frame.is_optimal.all())
