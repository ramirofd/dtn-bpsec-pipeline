"""Descriptive metrics for selected temporal routes, independent of optimization."""
from collections import Counter, defaultdict
from collections.abc import Iterable

from modules.domain import RouteRef
from pipelines.catalogs import AnnotationCatalog


def twin_metrics(annotations: AnnotationCatalog, selected: Iterable[RouteRef]) -> dict:
    """Count additional routes with the same ordered node path within a pair."""
    paths = defaultdict(set)
    counts = Counter()
    for ref in selected:
        paths[ref.pair].add(annotations.by_route[ref].node_path)
        counts[ref.pair] += 1
    total = sum(counts.values())
    distinct = sum(map(len, paths.values()))
    extra = total - distinct
    return dict(
        distinct_paths=distinct,
        extra_twins=extra,
        extra_twins_pct=100 * extra / total if total else float("nan"),
        pairs_with_twins=sum(len(group) < counts[p] for p, group in paths.items()),
        pairs_only_twins=sum(len(group) == 1 and counts[p] > 1 for p, group in paths.items()),
        min_distinct_paths=min(map(len, paths.values()), default=float("nan")),
    )
