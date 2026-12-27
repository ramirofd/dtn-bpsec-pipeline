"""Candidate enumeration inspired by ION BPv7 4.1.3s, bpv7/cgr/libcgr.c.

One region, effective OWLT supplied by the plan (including fractional seconds).
No forwarding, queues, bundle feasibility or persistent ION state. Unlike the
contact-only exclusions in ION, Route requires node-simple paths.
"""
from collections import defaultdict
from collections.abc import Callable
from heapq import heappop, heappush
from itertools import count
from math import inf

from modules.domain import ContactSnapshot
from .models import Contact, Route

Path = tuple[ContactSnapshot, ...]
Time = int | float


def _shortest(outgoing: dict[int, list[ContactSnapshot]], source: int, destination: int,
              now: Time, prefix: Path, excluded: set[ContactSnapshot]) -> tuple[Time, Path] | None:
    """computeDistanceToTerminus, with a heap instead of scanning the contact index."""
    node = prefix[-1].to if prefix else source
    settled = {c.frm for c in prefix}
    # FIFO: the first arrival at a node can wait for every later departure.
    # ION only updates a contact on strict improvement, so later visits cannot
    # improve any outgoing contact. Expand the first such arrival only.
    queue = [(now, 0, 0, node, 0, 0, prefix)]
    serial = count(1)
    best = {}
    deadline = inf
    while queue:
        arrival, depth, _, node, _, _, path = heappop(queue)
        if node == destination:
            return arrival, path
        if node in settled:
            continue
        settled.add(node)
        for c in outgoing.get(node, ()):
            if c.start > deadline:
                break
            if c.to in settled or c.end <= arrival or (depth == 0 and c in excluded):
                continue
            eta = max(arrival, c.start) + c.owlt
            # ION breaks arrival ties by hops, then rfx_order_contacts.
            label = (eta, depth + 1, c.frm, c.to, c.start)
            if eta > deadline or (c.to in best and best[c.to] <= label):
                continue
            best[c.to] = label
            if c.to == destination:
                deadline = eta
            heappush(queue, (*label, next(serial), path + (c,)))
    return None


def _route(path: Path, curr_time: Time) -> Route:
    # Route.refresh_metrics writes timing data to each hop. Never share these
    # working objects between results, even when they have a common prefix.
    hops = [Contact(c.frm, c.to, c.start, c.end, c.rate, confidence=c.confidence,
                    owlt=c.owlt) for c in path]
    route = Route(hops[0])
    for hop in hops[1:]:
        route.append(hop)
    if curr_time:
        route.refresh_metrics(curr_time=curr_time)
    return route


def cgr_ion_yen(source: int, destination: int, curr_time: Time, contacts: Path,
                num_routes: int, *, on_route: Callable[[int], None] | None = None) -> list[Route]:
    """Return up to K routes, retaining known alternatives across spur searches."""
    if source == destination:
        return []
    outgoing = defaultdict(list)
    for c in contacts:
        if c.end > curr_time:
            outgoing[c.frm].append(c)
    for edges in outgoing.values():
        edges.sort(key=lambda c: c.start)

    first = _shortest(outgoing, source, destination, curr_time, (), set())
    if first is None:
        return []
    _, path = first
    spur = 0
    routes = []
    known = []
    seen = {path}
    serial = count()
    # Index the next contacts of selectedRoutes by exact temporal prefix.
    used = defaultdict(set)
    while True:
        routes.append(_route(path, curr_time))
        if on_route is not None:
            on_route(len(routes))
        if len(routes) >= num_routes:
            break

        # computeAnotherRoute starts at the spur that produced this path.
        # Earlier deviations are already represented in knownRoutes.
        now = curr_time
        for i, hop in enumerate(path):
            prefix = path[:i]
            used[prefix].add(hop)
            if i >= spur:
                result = _shortest(outgoing, source, destination, now, prefix, used[prefix])
                if result is not None:
                    arrival, candidate = result
                    if candidate not in seen:
                        seen.add(candidate)
                        # Equal arrivals retain insertion order in knownRoutes.
                        heappush(known, (arrival, next(serial), i, candidate))
            now = max(now, hop.start) + hop.owlt
        if not known:
            break
        _, _, spur, path = heappop(known)
    return routes
