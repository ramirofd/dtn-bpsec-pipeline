"""Independent resource-union oracle for the two model-6 budgets."""
import itertools
import unittest

from models import model6_max_connectivity_then_routes as model6
from models.common.gateway_budgets import percentage_limit, resource_universe
from modules.domain import RouteRef
from tests.builders import make_topology
from tests.test_12_transit_gateway_optimization import make_annotations, with_stored_bdt, gp


def fixture():
    annotations = make_annotations(make_topology({10: (1,), 11: (2,), 20: (3, 4, 5, 6), 30: (8,), 31: (9,)}), {
        (1, 8): [(1, 3, 4, 8), (1, 5, 6, 8)],
        (2, 9): [(2, 3, 4, 9)],
        (8, 1): [(8, 4, 3, 1)],
        (2, 8): [(2, 3, 8)],
        (9, 1): [],
    })
    # Explicit distinct scopes, independent of the security planner.
    alternatives = [
        ((1, 8), 1, {3, 4}, {('GG', 10, 20), ('NG', 3, 20), ('GG', 20, 30)}, 10),
        ((1, 8), 2, {5, 6}, {('GG', 10, 20), ('NG', 5, 20), ('GG', 20, 30)}, 1),
        ((2, 9), 1, {3, 4}, {('GG', 11, 20), ('NG', 3, 20), ('GG', 20, 31)}, 3),
        ((8, 1), 1, {3, 4}, {('GG', 30, 20), ('NG', 4, 20), ('GG', 20, 10)}, 4),
        ((2, 8), 1, {3}, {('GG', 11, 20), ('GG', 20, 30)}, 2),
    ]
    return with_stored_bdt(annotations, {RouteRef(p, i): b for p, i, g, k, b in alternatives}), alternatives


class PercentageTests(unittest.TestCase):
    def test_floor_and_invalid_percentages(self):
        self.assertEqual(percentage_limit(29, 100), 29)
        self.assertEqual(percentage_limit(33.3, 3), 0)
        self.assertEqual(percentage_limit(100, 0), 0)
        for value in (-1, 101, float('nan'), float('inf'), True, '50', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                percentage_limit(value, 10)

    def test_universe_excludes_resources_of_ineligible_routes(self):
        annotations = make_annotations(make_topology({10: (1,), 20: (3, 4), 30: (8,), 40: (9,)}), {
            (1, 8): [(1, 3, 4, 8)], (1, 9): [(1, 9)],
        })
        problem, gateways, keys = resource_universe(annotations, transit_network_id=20)
        self.assertEqual(gateways, {3, 4})
        self.assertEqual(len(keys), 3)
        self.assertGreater(len(problem.key_scopes), len(keys))


@unittest.skipIf(gp is None, 'gurobipy unavailable')
class DualBudgetMILPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = gp.Env(empty=True)
        cls.env.setParam('OutputFlag', 0)
        try:
            cls.env.start()
        except gp.GurobiError as error:
            cls.env.dispose()
            raise unittest.SkipTest(f'Gurobi license unavailable: {error}')
        cls.addClassCleanup(cls.env.dispose)

    def test_cartesian_sweep_matches_exhaustive_oracle(self):
        annotations, alternatives = fixture()
        for symmetric in (False, True):
            def normalize(keys):
                return {(kind, *sorted((a, b))) if symmetric and kind == 'GG' else (kind, a, b)
                        for kind, a, b in keys}
            total_keys = len(set().union(*(normalize(a[3]) for a in alternatives)))
            feasible = []
            for mask in itertools.product((False, True), repeat=len(alternatives)):
                chosen = [a for a, selected in zip(alternatives, mask) if selected]
                pairs = {a[0] for a in chosen}
                gateways = set().union(*(a[2] for a in chosen))
                keys = set().union(*(normalize(a[3]) for a in chosen))
                feasible.append((len(gateways), len(keys), len(pairs), len(chosen)))
            result = model6.solve(annotations, transit_network_id=20,
                gateway_budget_pcts=(100, 0, 25, 50, 75, 100), key_budget_pcts=(100, 0, 25, 50, 75, 100),
                symmetric_keys=symmetric, env=self.env)
            frame = result.to_frame()
            self.assertEqual(len(frame), 36)
            self.assertEqual(set(frame.candidate_keys), {total_keys})
            for row in frame.itertuples():
                expected = max((p, r) for g, k, p, r in feasible if g <= row.max_gateways and k <= row.max_keys)
                self.assertTrue(row.is_optimal)
                self.assertEqual((row.selected_pairs, row.selected_routes), expected)
                self.assertLessEqual(row.selected_gateways, row.max_gateways)
                self.assertLessEqual(row.selected_keys, row.max_keys)
                self.assertEqual(row.total_pairs, 5)
            baseline = frame.iloc[0]
            self.assertEqual(baseline.selected_pairs, 4)

    def test_builder_enforces_both_limits_and_exact_unions(self):
        annotations, _ = fixture()
        with gp.Model(env=self.env) as model:
            bindings = model6.build(model, annotations, transit_network_id=20,
                                    gateway_budget_pct=50, key_budget_pct=50)
            model.optimize()
            routes = [ref for ref, var in bindings.activation.route_vars.items() if var.X > .5]
            keys = {scope for scope, var in bindings.key_activation.key_vars.items() if var.X > .5}
            required = {scope for ref in routes for scope in bindings.key_activation.problem.requirements[ref].required_key_scopes}
            self.assertEqual(keys, required)
            self.assertLessEqual(len(keys), 4)
            self.assertLessEqual(sum(v.X for v in bindings.activation.gateway_vars.values()), 2)

    def test_empty_universe_and_invalid_sweeps(self):
        annotations = make_annotations(make_topology({10: (1,), 20: (3,), 30: (8,)}), {(1, 8): []})
        frame = model6.solve(annotations, transit_network_id=20, env=self.env).to_frame()
        self.assertEqual(frame.iloc[0].selected_keys, 0)
        self.assertEqual(frame.iloc[0].selected_pairs, 0)
        for kwargs in ({'gateway_budget_pcts': ()}, {'key_budget_pcts': (-1,)},
                       {'gateway_budget_pcts': (50,), 'gateway_budgets': (1,)}):
            with self.assertRaises(ValueError):
                model6.solve(annotations, transit_network_id=20, env=self.env, **kwargs)


if __name__ == '__main__':
    unittest.main()
