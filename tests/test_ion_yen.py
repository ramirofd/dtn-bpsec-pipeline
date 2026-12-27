import unittest

from modules.domain import ContactSnapshot, Scenario
from pipelines.routing import CGRIonYenRouting, RoutingBatchRequest, RoutingRequest
from pipelines.simulation import RoutingStage
from tests.builders import make_topology


def edge(a, b, start=0, end=100, delay=0):
    return ContactSnapshot(a, b, start, end, 10, delay)


class IonYenTests(unittest.TestCase):
    topology = make_topology({1: (1, 2, 3, 4, 5)})

    def compute(self, *contacts, now=0, k=10):
        request = RoutingRequest(1, 5, now, contacts, self.topology, num_routes=k)
        return CGRIonYenRouting().compute_routes(request)

    def test_known_routes_fifo_and_contact_index(self):
        # Equal arrivals: Dijkstra selects the lowest final sender first.
        # The source deviation then precedes the equally fast deeper spur.
        contacts = (edge(1, 3), edge(3, 5, 5), edge(1, 2),
                    edge(2, 5, 5), edge(2, 4), edge(4, 5, 5))
        for sequence in (contacts, contacts[::-1]):
            routes = self.compute(*sequence)
            self.assertEqual([[c.to for c in r.hops] for r in routes],
                             [[2, 5], [3, 5], [2, 4, 5]])

    def test_equal_arrival_known_routes_keep_discovery_order_even_if_longer(self):
        routes = self.compute(edge(1, 2), edge(2, 5, 1), edge(2, 5, 3),
                              edge(1, 3), edge(3, 4), edge(4, 5, 3))
        self.assertEqual([len(r.hops) for r in routes], [2, 3, 2])

    def test_windows_not_nodes_define_identity_and_prefixes(self):
        contacts = (edge(1, 2, 0, 1), edge(1, 2, 2, 3), edge(2, 5, 4, 5),
                    edge(2, 5, 6, 7), edge(2, 1), edge(2, 5, 6, 7))
        routes = self.compute(*contacts)
        self.assertEqual([tuple(c.start for c in r.hops) for r in routes],
                         [(0, 4), (2, 4), (0, 6), (2, 6)])
        self.assertIsNot(routes[0].hops[0], routes[2].hops[0])
        self.assertEqual([r.best_delivery_time for r in routes], [4, 4, 6, 6])

    def test_start_time_and_spur_arrival_are_respected(self):
        routes = self.compute(edge(1, 2, delay=.25), edge(2, 5, end=8.25),
                              edge(2, 5, end=10, delay=.5), edge(2, 5, 12), now=8)
        self.assertEqual([r.best_delivery_time for r in routes], [8.75, 12])
        self.assertEqual(routes[0].hops[0].first_byte_tx_time, 8)
        self.assertEqual(routes[0].volume, 17.5)
        self.assertEqual(self.compute(edge(1, 5, end=8), now=8), [])

    def test_stage_limit_callback_and_isolation(self):
        scenario = Scenario(self.topology, (edge(1, 5, 2), edge(1, 5, 1)), ((1, 5),))
        stage = RoutingStage(CGRIonYenRouting(max_routes=1))
        progress = []
        for k, count in [(None, 1), (3, 2), (1, 1)]:
            result = stage.compute(RoutingBatchRequest(scenario, num_routes=k),
                                   on_route=progress.append)
            self.assertEqual(len(result.by_id), count)
            self.assertEqual(next(iter(result.by_id.values())).best_delivery_time, 1)
        self.assertEqual(progress, [1, 1, 2, 1])
        with self.assertRaises(ValueError):
            CGRIonYenRouting(max_routes=0)
