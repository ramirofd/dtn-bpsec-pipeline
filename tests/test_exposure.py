from math import isnan
from types import SimpleNamespace
import unittest

from pipelines.activation.tracing import mean_data_at_rest_exposure_pct


def route(nodes, *operations):
    return SimpleNamespace(
        pair=(nodes[0], nodes[-1]), node_path=nodes,
        operations=[SimpleNamespace(source_node=a, acceptor_node=b) for a, b in operations],
    )


class ExposureTests(unittest.TestCase):
    def test_equal_weight_per_route(self):
        short = route([0, 1, 2, 11], (0, 1), (1, 11))
        long = route(list(range(12)), (0, 1), (1, 11))
        direct = route([0, 11], (0, 11))
        self.assertEqual(mean_data_at_rest_exposure_pct([short, long, direct]), 30)

    def test_only_distinct_intermediates_on_the_route_count(self):
        repeated = route([0, 1, 2, 1, 3], (0, 1), (1, 3), (0, 9))
        self.assertEqual(mean_data_at_rest_exposure_pct([repeated]), 50)
        self.assertEqual(mean_data_at_rest_exposure_pct([route([0, 1, 2], (0, 2))]), 0)

    def test_no_evaluable_routes(self):
        for routes in ([], [route([0, 1], (0, 1))]):
            self.assertTrue(isnan(mean_data_at_rest_exposure_pct(routes)))
