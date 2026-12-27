from math import isnan
import unittest

from models.common.twin_metrics import twin_metrics
from pipelines.simulation import RouteAnnotationStage
from tests.builders import make_contact, make_route, make_route_catalog, make_topology

def fixture():
    topology = make_topology({10: (1,), 11: (2,), 20: (3, 4), 30: (8,)})
    pairs = ((1, 8), (2, 8), (8, 1), (2, 1))

    def via(src, node, dst, start=0):
        return make_route([make_contact(src, node), make_contact(node, dst, start=start)])

    return RouteAnnotationStage().annotate(make_route_catalog(
        topology=topology, pairs=pairs, routes_by_pair={
            (1, 8): (via(1, 3, 8), via(1, 3, 8, 10), via(1, 4, 8)),
            (2, 8): (via(2, 3, 8), via(2, 4, 8)),
            (8, 1): (via(8, 3, 1), make_route([make_contact(8, 1)])),
            (2, 1): (),
        }))


class TwinMetricsTests(unittest.TestCase):
    def test_empty_selection(self):
        result = twin_metrics(fixture(), ())
        self.assertTrue(isnan(result['extra_twins_pct']))
        self.assertTrue(isnan(result['min_distinct_paths']))
        self.assertEqual(result['pairs_with_twins'], 0)

    def test_single_route_is_not_a_pair_with_twins(self):
        ann = fixture()
        refs = ann.routes.routes_by_pair
        result = twin_metrics(ann, iter((*refs[1, 8][:2], refs[2, 8][0])))
        self.assertEqual(result['distinct_paths'], 2)
        self.assertEqual(result['pairs_with_twins'], 1)
        self.assertEqual(result['pairs_only_twins'], 1)
        self.assertAlmostEqual(result['extra_twins_pct'], 100 / 3)

    def test_repeated_path_and_another_path(self):
        ann = fixture()
        result = twin_metrics(ann, ann.routes.routes_by_pair[1, 8])
        self.assertEqual(result['min_distinct_paths'], 2)
        self.assertEqual(result['pairs_with_twins'], 1)
        self.assertEqual(result['pairs_only_twins'], 0)
        self.assertEqual(result['extra_twins'], 1)
