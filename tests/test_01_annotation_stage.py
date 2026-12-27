from __future__ import annotations

from dataclasses import replace
import unittest

from modules.domain import RouteCandidate, RouteRef
from pipelines.catalogs import AnnotationCatalog, RouteCatalog
from pipelines.simulation import RouteAnnotationStage
from tests.builders import make_contact, make_route, make_route_catalog, make_topology


class RouteAnnotationStageTests(unittest.TestCase):
    def setUp(self):
        topology = make_topology({1: (1, 2), 2: (3, 4), 3: (5,)})
        route = make_route((make_contact(1, 2), make_contact(2, 3), make_contact(3, 4), make_contact(4, 5)))
        self.routes = make_route_catalog(topology=topology, pairs=((1, 5), (5, 1)), routes_by_pair={(1, 5): (route,)})
        self.ref = RouteRef((1, 5), 1)

    def test_marks_boundary_crossings_and_gateway_nodes(self) -> None:
        result = RouteAnnotationStage().annotate(self.routes)
        annotated = result.by_route[self.ref]
        self.assertIs(result.routes, self.routes)
        self.assertEqual(annotated.ref, self.ref)
        self.assertEqual(annotated.node_path, (1, 2, 3, 4, 5))
        self.assertEqual(annotated.network_path, (1, 1, 2, 2, 3))
        self.assertEqual(tuple((c.exit_node, c.entrance_node) for c in annotated.boundary_crossings), ((2, 3), (4, 5)))
        self.assertEqual(annotated.gateway_nodes, frozenset({2, 3, 4, 5}))
        self.assertEqual(result.routes.routes_by_pair[(5, 1)], ())

    def test_network_gateways_are_queryable_without_security_or_optimization(self) -> None:
        annotations = RouteAnnotationStage().annotate(self.routes)
        route = annotations.by_route[self.ref]
        self.assertEqual(route.network_gateways(1), (None, 2))
        self.assertEqual(route.network_gateways(2), (3, 4))
        self.assertEqual(route.network_gateways(3), (5, None))
        self.assertEqual(route.network_gateways(999), (None, None))
        self.assertEqual(annotations.network_gateways(2), {self.ref: (3, 4)})
        self.assertIs(annotations.routes, self.routes)
        with self.assertRaises(TypeError):
            annotations.network_gateways(2)[self.ref] = (4, 3)
        for invalid in (999, True, 2.0, "2"):
            with self.subTest(network=invalid), self.assertRaises(ValueError):
                annotations.network_gateways(invalid)

    def test_network_gateways_use_first_entrance_and_last_exit_across_reentry(self) -> None:
        topology = make_topology({10: (1, 2), 20: (3, 4, 5, 6), 30: (7,), 40: (8,)})
        path = (1, 3, 5, 7, 6, 4, 8, 2)
        route = make_route(make_contact(src, dst) for src, dst in zip(path, path[1:]))
        routes = make_route_catalog(topology=topology, pairs=((1, 2),), routes_by_pair={(1, 2): (route,)})
        annotation = RouteAnnotationStage().annotate(routes).by_route[RouteRef((1, 2), 1)]
        self.assertEqual(annotation.network_gateways(20), (3, 4))
        self.assertEqual(annotation.network_gateways(30), (7, 7))
        self.assertEqual(annotation.network_gateways(40), (8, 8))

    def test_identity_remains_correct_after_catalog_reordering(self) -> None:
        first = self.routes.by_id[self.ref]
        second_ref = RouteRef((1, 5), 2)
        second = replace(first, ref=second_ref)
        catalog = RouteCatalog(self.routes.scenario, {second_ref: second, self.ref: first})
        annotations = RouteAnnotationStage().annotate(catalog)
        self.assertEqual(catalog.routes_by_pair[(1, 5)], (self.ref, second_ref))
        self.assertEqual(annotations.by_route[self.ref].ref, self.ref)
        self.assertEqual(annotations.by_route[second_ref].ref, second_ref)

    def test_missing_annotation_and_mismatched_identity_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, 'exactly'):
            AnnotationCatalog(self.routes, {})
        annotation = RouteAnnotationStage().annotate(self.routes).by_route[self.ref]
        with self.assertRaisesRegex(ValueError, 'reference'):
            AnnotationCatalog(self.routes, {self.ref: replace(annotation, ref=RouteRef((1, 5), 2))})
        with self.assertRaisesRegex(ValueError, 'reference'):
            RouteCatalog(self.routes.scenario, {RouteRef((1, 5), 2): self.routes.by_id[self.ref]})

    def test_empty_or_disconnected_route_is_rejected_at_domain_boundary(self) -> None:
        with self.assertRaisesRegex(ValueError, 'at least one hop'):
            RouteCandidate(self.ref, (), 0, 0, 1)
        contacts = self.routes.by_id[self.ref].contacts
        with self.assertRaisesRegex(ValueError, 'continuous'):
            RouteCandidate(self.ref, (contacts[0], contacts[-1]), 0, 0, 1)

    def test_catalog_copies_mapping_before_exposing_it(self) -> None:
        by_id = dict(self.routes.by_id)
        catalog = RouteCatalog(self.routes.scenario, by_id)
        by_id.clear()
        self.assertEqual(len(catalog.by_id), 1)
        result = RouteAnnotationStage().annotate(catalog)
        with self.assertRaises(TypeError):
            result.by_route[self.ref] = None

    def test_injected_annotation_must_preserve_hop_indices(self) -> None:
        annotation = RouteAnnotationStage().annotate(self.routes).by_route[self.ref]
        corrupt_hops = (replace(annotation.hops[0], hop_index=3), *annotation.hops[1:])
        with self.assertRaisesRegex(ValueError, "indices and endpoints"):
            AnnotationCatalog(self.routes, {self.ref: replace(annotation, hops=corrupt_hops)})
