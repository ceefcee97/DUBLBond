"""Construct source multigraphs from normalized vector or raster paths."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import accumulate, pairwise
from math import dist

from shapely.geometry import LineString, Point
from shapely.strtree import STRtree

from .config import GeometrySettings
from .crossings import add_crossing_alternatives
from .geometry import GeometryEdge, GeometryGraph, GeometryNode, IntersectionEvent
from .geometry_analysis import analyze_graph, simplify_graph
from .models import Point2D
from .preprocessing.models import GeometricPath, GeometryDocument


@dataclass(frozen=True)
class _Segment:
    path: int
    index: int
    start: Point2D
    end: Point2D
    shape: LineString


@dataclass
class _PathCuts:
    path: GeometricPath
    distances: tuple[float, ...]
    cuts: dict[float, Point2D]


def _key(point: Point2D) -> Point2D:
    return round(point[0], 11), round(point[1], 11)


def _prepare(document: GeometryDocument) -> list[_PathCuts]:
    result = []
    for path in document.paths:
        lengths = tuple(accumulate((dist(a, b) for a, b in pairwise(path.points)), initial=0.0))
        cuts = {0.0: _key(path.points[0]), round(lengths[-1], 11): _key(path.points[-1])}
        result.append(_PathCuts(path, lengths, cuts))
    return result


def _intersections(geometry: object) -> list[tuple[Point2D, bool]]:
    if isinstance(geometry, Point):
        return [] if geometry.is_empty else [((float(geometry.x), float(geometry.y)), False)]
    if isinstance(geometry, LineString):
        return (
            []
            if geometry.is_empty
            else [(tuple(geometry.coords[0]), True), (tuple(geometry.coords[-1]), True)]
        )
    return [hit for part in getattr(geometry, "geoms", ()) for hit in _intersections(part)]


def _position(segment: _Segment, cuts: _PathCuts, point: Point2D) -> float:
    index = segment.index
    if point == segment.start:
        return round(cuts.distances[index], 11)
    if point == segment.end:
        return round(cuts.distances[index + 1], 11)
    offset = float(segment.shape.project(Point(point)))
    return round(cuts.distances[index] + offset, 11)


def _is_adjacent(first: _Segment, second: _Segment, path: GeometricPath) -> bool:
    return first.path == second.path and (
        abs(first.index - second.index) <= 1
        or (path.closed and {first.index, second.index} == {0, len(path.points) - 2})
    )


def _vector_cuts(
    paths: list[_PathCuts], settings: GeometrySettings
) -> tuple[IntersectionEvent, ...]:
    segments = [
        _Segment(path_number, index, _key(a), _key(b), LineString((_key(a), _key(b))))
        for path_number, item in enumerate(paths)
        if item.path.origin == "vector"
        for index, (a, b) in enumerate(pairwise(item.path.points))
        if _key(a) != _key(b)
    ]
    if not segments:
        return ()
    tree = STRtree([segment.shape for segment in segments])
    computed = 0
    grouping: dict[Point2D, tuple[set[str], bool, bool]] = {}
    for index, segment in enumerate(segments):
        current = paths[segment.path]
        for raw_match in sorted(tree.query(segment.shape)):
            match = int(raw_match)
            if match <= index:
                continue
            other = segments[match]
            there = paths[other.path]
            computed += 1
            if computed > 350_000:
                raise ValueError("Vector intersection comparisons exceeded their resource limit.")
            adjacent = _is_adjacent(segment, other, current.path)
            intersection = segment.shape.intersection(other.shape)
            for point, overlap in _intersections(intersection):
                if adjacent and not overlap:
                    continue
                point = _key(point)
                at_first = _position(segment, current, point)
                at_second = _position(other, there, point)
                first_interior = 0 < at_first < round(current.distances[-1], 11)
                second_interior = 0 < at_second < round(there.distances[-1], 11)
                ambiguous = not overlap and first_interior and second_interior
                previous_paths, previous_ambiguous, previous_overlap = grouping.get(
                    point, (set(), False, False)
                )
                grouping[point] = (
                    previous_paths | {current.path.id, there.path.id},
                    previous_ambiguous or ambiguous,
                    previous_overlap or overlap,
                )
                if settings.crossing_policy == "independent" and ambiguous:
                    continue
                current.cuts[at_first] = point
                there.cuts[at_second] = point
    return tuple(
        IntersectionEvent(
            point=point,
            path_ids=tuple(sorted(path_ids)),
            kind="overlap" if overlap else "crossing" if ambiguous else "junction",
            connected=settings.crossing_policy != "independent" or not ambiguous or overlap,
            alternative_available=settings.crossing_policy == "connected_with_alternatives"
            and ambiguous
            and not overlap,
        )
        for point, (path_ids, ambiguous, overlap) in sorted(grouping.items())
    )


def _edge_points(
    item: _PathCuts, low: float, high: float
) -> tuple[tuple[Point2D, ...], tuple[int, ...]]:
    first = bisect_right(item.distances, low + 1e-11)
    stop = bisect_left(item.distances, high - 1e-11)
    points = [item.cuts[low]]
    protected = []
    for index in range(first, stop):
        point = _key(item.path.points[index])
        if point != points[-1]:
            points.append(point)
            if index in item.path.protected:
                protected.append(len(points) - 1)
    endpoint = item.cuts[high]
    if points[-1] != endpoint:
        points.append(endpoint)
    return tuple(points), tuple(index for index in protected if index < len(points) - 1)


def build_geometry_graph(
    document: GeometryDocument, settings: GeometrySettings | None = None
) -> GeometryGraph:
    """Split genuine vector intersections and retain raster junction topology."""
    settings = settings if settings is not None else GeometrySettings()
    paths = _prepare(document)
    intersections = _vector_cuts(paths, settings)
    coordinates: dict[Point2D, str] = {}
    node_refs: dict[str, set[str]] = {}
    edges: list[GeometryEdge] = []
    matches: dict[tuple[str, str], list[tuple[int, LineString]]] = {}

    def node_id(point: Point2D, source: str) -> str:
        identifier = coordinates.setdefault(point, f"n{len(coordinates)}")
        node_refs.setdefault(identifier, set()).add(source)
        return identifier

    for item in paths:
        path = item.path
        if len(path.points) == 1:
            node_id(_key(path.points[0]), path.id)
            continue
        for low, high in pairwise(sorted(item.cuts)):
            points, protected = _edge_points(item, low, high)
            if len(points) < 2:
                continue
            start = node_id(points[0], path.id)
            end = node_id(points[-1], path.id)
            pair = tuple(sorted((start, end)))
            shape = LineString(points)
            existing = matches.setdefault((pair[0], pair[1]), [])
            for index, candidate in existing:
                if shape.equals(candidate):
                    edge = edges[index]
                    refs = tuple(sorted(set(edge.source_refs) | {path.id}))
                    edges[index] = edge.model_copy(update={"source_refs": refs})
                    break
            else:
                existing.append((len(edges), shape))
                edges.append(
                    GeometryEdge(
                        id=f"e{len(edges)}",
                        start=start,
                        end=end,
                        points=points,
                        landmarks=protected if settings.protect_landmarks else (),
                        source_refs=(path.id,),
                    )
                )
    nodes = tuple(
        GeometryNode(id=identifier, point=point, source_refs=tuple(sorted(node_refs[identifier])))
        for point, identifier in coordinates.items()
    )
    graph = GeometryGraph(nodes=nodes, edges=tuple(edges), intersections=intersections)
    simplified = simplify_graph(graph, 0.008 * (1 - document.detail_level))
    annotated = add_crossing_alternatives(
        simplified, settings, raster=all(path.origin == "skeleton" for path in document.paths)
    )
    return analyze_graph(annotated, settings)
