"""Represent the independent-path alternative for ambiguous four-arm crossings."""

from math import hypot

from .config import GeometrySettings
from .geometry import GeometryGraph, IntersectionEvent
from .models import Point2D


def _opposing_arms(
    arms: list[tuple[str, Point2D, tuple[str, ...]]],
) -> tuple[tuple[str, str], ...]:
    if len(arms) != 4:
        return ()
    options = []
    for pairs in (((0, 1), (2, 3)), ((0, 2), (1, 3)), ((0, 3), (1, 2))):
        penalty = 0.0
        continuation = 0
        for first, second in pairs:
            _, (ax, ay), refs_a = arms[first]
            _, (bx, by), refs_b = arms[second]
            penalty += hypot(ax + bx, ay + by)
            continuation += bool(set(refs_a).intersection(refs_b))
        if penalty < 0.8:
            options.append((-continuation, penalty, pairs))
    if not options:
        return ()
    _, _, best = min(options)
    return tuple((arms[a][0], arms[b][0]) for a, b in best)


def add_crossing_alternatives(
    graph: GeometryGraph, settings: GeometrySettings, *, raster: bool
) -> GeometryGraph:
    """Record crossing continuations or apply a detached raster crossing alternative."""
    arms_at: dict[str, list[tuple[str, Point2D, tuple[str, ...]]]] = {
        node.id: [] for node in graph.nodes
    }
    for edge in graph.edges:
        for key, node_id, point, following in (
            ("start", edge.start, edge.points[0], edge.points[1]),
            ("end", edge.end, edge.points[-1], edge.points[-2]),
        ):
            x, y = following[0] - point[0], following[1] - point[1]
            length = hypot(x, y)
            arms_at[node_id].append(
                (f"{edge.id}:{key}", (x / length, y / length), edge.source_refs)
            )

    existing = {event.point: event for event in graph.intersections}
    events = []
    replacements: dict[str, tuple[tuple[str, str], ...]] = {}
    for node in graph.nodes:
        original = existing.pop(node.point, None)
        if raster or (original is not None and original.alternative_available):
            arms = sorted(arms_at[node.id])
            pairings = _opposing_arms(arms)
            if pairings:
                independent = raster and settings.crossing_policy == "independent"
                events.append(
                    IntersectionEvent(
                        point=node.point,
                        path_ids=tuple(sorted({ref for _, _, refs in arms for ref in refs})),
                        kind="crossing",
                        connected=not independent,
                        alternative_available=settings.crossing_policy
                        == "connected_with_alternatives",
                        pairings=pairings,
                    )
                )
                if independent:
                    replacements[node.id] = pairings
                continue
        if original is not None:
            events.append(original)
    events.extend(existing.values())
    if not replacements:
        return graph.model_copy(
            update={"intersections": tuple(sorted(events, key=lambda item: item.point))}
        )

    nodes = []
    ends: dict[str, str] = {}
    for node in graph.nodes:
        if node.id not in replacements:
            nodes.append(node)
            continue
        for index, pair in enumerate(replacements[node.id]):
            identifier = f"{node.id}-{index}"
            nodes.append(node.model_copy(update={"id": identifier}))
            ends.update((key, identifier) for key in pair)
    edges = tuple(
        edge.model_copy(
            update={
                "start": ends.get(f"{edge.id}:start", edge.start),
                "end": ends.get(f"{edge.id}:end", edge.end),
            }
        )
        for edge in graph.edges
    )
    return GeometryGraph(
        nodes=tuple(nodes),
        edges=edges,
        intersections=tuple(sorted(events, key=lambda item: item.point)),
    )
