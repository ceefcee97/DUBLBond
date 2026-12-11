"""Topology-preserving simplification and source graph analysis."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations, pairwise
from math import dist, pi

import networkx as nx
import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

from .config import GeometrySettings
from .geometry import BridgeProposal, GeometryEdge, GeometryGraph, Region, Symmetry
from .models import Point2D


def simplify_graph(graph: GeometryGraph, tolerance: float) -> GeometryGraph:
    """Simplify between protected landmarks without changing edge intersections."""
    if tolerance <= 0 or not graph.edges:
        return graph
    wires = [LineString(edge.points) for edge in graph.edges]
    tree = STRtree(wires)
    result = list(graph.edges)
    for index, edge in enumerate(result):
        if len(edge.points) <= 2:
            continue
        anchors = (0, *edge.landmarks, len(edge.points) - 1)
        points = [edge.points[0]]
        landmarks = []
        for a, b in pairwise(anchors):
            shape = LineString(edge.points[a : b + 1]).simplify(tolerance, preserve_topology=True)
            points.extend(tuple(point) for point in list(shape.coords)[1:])
            if b < len(edge.points) - 1:
                landmarks.append(len(points) - 1)
        if tuple(points) == edge.points:
            continue
        if edge.start == edge.end and len(set(points)) < 3:
            continue
        new_wire = LineString(points)
        old_wire = wires[index]
        if new_wire.is_simple != old_wire.is_simple:
            continue
        candidates = {int(item) for item in tree.query(old_wire)} - {index}
        if len(candidates) > 256:
            continue
        if any(
            not new_wire.intersection(wires[other]).equals(old_wire.intersection(wires[other]))
            for other in candidates
        ):
            continue
        wires[index] = new_wire
        result[index] = edge.model_copy(
            update={"points": tuple(points), "landmarks": tuple(landmarks)}
        )
    return graph.model_copy(update={"edges": tuple(result)})


def _cycle_basis(graph: GeometryGraph) -> tuple[tuple[str, ...], ...]:
    simple = nx.Graph()
    simple.add_nodes_from(("node", node.id) for node in graph.nodes)
    for edge in graph.edges:
        key = ("edge", edge.id)
        simple.add_edge(("node", edge.start), key)
        if edge.start == edge.end:
            simple.add_edge(key, ("loop", edge.id))
            key = ("loop", edge.id)
        simple.add_edge(key, ("node", edge.end))
    return tuple(
        sorted(
            tuple(sorted(identifier for kind, identifier in cycle if kind == "edge"))
            for cycle in nx.cycle_basis(simple)
        )
    )


def _regions(graph: GeometryGraph) -> tuple[Region, ...]:
    if not graph.edges or len(graph.edges) > 2_048:
        return ()
    shapes = [LineString(edge.points) for edge in graph.edges]
    tree = STRtree(shapes)
    polygons = sorted(
        polygonize(unary_union(shapes)), key=lambda polygon: (-polygon.area, polygon.bounds)
    )
    shells = [Polygon(polygon.exterior) for polygon in polygons]
    result = []
    for i, polygon in enumerate(polygons):
        parents = [j for j in range(i) if shells[j].contains(shells[i])]
        edges = tuple(
            sorted(
                graph.edges[index].id
                for index in (int(item) for item in tree.query(polygon.boundary))
                if polygon.boundary.intersection(shapes[index]).length > 1e-10
            )
        )
        result.append(
            Region(
                id=f"region-{i}",
                area=float(polygon.area),
                perimeter=float(polygon.length),
                circularity=min(1.0, 4 * pi * polygon.area / polygon.length**2),
                edge_ids=edges,
                parent_id=f"region-{parents[-1]}" if parents else None,
            )
        )
    return tuple(result)


def _sample_edge(edge: GeometryEdge, count: int) -> list[Point2D]:
    shape = LineString(edge.points)
    return [
        (float(point.x), float(point.y))
        for i in range(count)
        for point in (shape.interpolate(i / (count - 1), normalized=True),)
    ]


def _symmetry(graph: GeometryGraph, network: nx.MultiGraph) -> tuple[Symmetry, ...]:
    if len(graph.nodes) > 2_048:
        return ()
    points: list[Point2D] = [node.point for node in graph.nodes]
    samples_per_edge = max(2, min(40, 4096 // max(1, len(graph.edges))))
    for edge in graph.edges:
        points.extend(_sample_edge(edge, samples_per_edge))
    array = np.asarray(points, dtype=np.float64)
    spatial = STRtree(
        [LineString(edge.points) for edge in graph.edges]
        + [Point(node.point) for node in graph.nodes]
    )
    center = (np.max(array, axis=0) + np.min(array, axis=0)) / 2
    relations = []
    for dim in range(2):
        reflected = array.copy()
        reflected[:, dim] = 2 * center[dim] - reflected[:, dim]
        _, distances = spatial.query_nearest(
            [Point(point) for point in reflected], all_matches=False, return_distance=True
        )
        confidence = float(np.mean(distances <= 0.01))
        if confidence < 0.8:
            continue
        matches = []
        for node, target in zip(graph.nodes, reflected, strict=False):
            degree = network.degree(node.id)
            similar = sorted(
                (dist(other.point, target), other.id)
                for other in graph.nodes
                if degree == network.degree(other.id) and dist(other.point, target) <= 0.01
            )
            if similar:
                matches.append((node.id, similar[0][1]))
        relations.append(
            Symmetry(
                axis="vertical" if dim == 0 else "horizontal",
                position=float(center[dim]),
                confidence=confidence,
                node_matches=tuple(matches),
            )
        )
    return tuple(relations)


@dataclass(frozen=True)
class _Location:
    ref: str
    point: Point2D


def _bridges(graph: GeometryGraph, network: nx.MultiGraph) -> tuple[BridgeProposal, ...]:
    groups = sorted(tuple(sorted(component)) for component in nx.connected_components(network))
    if len(groups) > 256 or len(groups) < 2:
        return ()
    group_by_node = {node_id: index for index, group in enumerate(groups) for node_id in group}
    choices: dict[int, list[_Location]] = defaultdict(list)
    for node in graph.nodes:
        choices[group_by_node[node.id]].append(_Location(node.id, node.point))
    for edge in graph.edges:
        choices[group_by_node[edge.start]].extend(
            _Location(edge.id, point) for point in _sample_edge(edge, 9)[1:-1]
        )
    trees = {key: cKDTree([choice.point for choice in items]) for key, items in choices.items()}
    result = []
    for first, second in combinations(range(len(groups)), 2):
        distances, indices = trees[second].query(
            [item.point for item in choices[first]], distance_upper_bound=0.15
        )
        ranked = sorted(
            (float(cost), left.ref, right.ref, left.point, right.point)
            for left, cost, index in zip(choices[first], distances, indices, strict=True)
            if 0 < cost < 0.15
            for right in (choices[second][int(index)],)
        )
        used: set[tuple[str, str]] = set()
        for cost, first_ref, second_ref, first_point, second_point in ranked:
            if (first_ref, second_ref) in used:
                continue
            used.add((first_ref, second_ref))
            result.append(
                BridgeProposal(
                    components=(first, second),
                    features=(first_ref, second_ref),
                    points=(first_point, second_point),
                    cost=cost,
                    reason="nearby source features",
                )
            )
            if len(used) == 3:
                break
    return tuple(
        sorted(result, key=lambda item: (item.cost, item.components, item.features, item.points))
    )


def analyze_graph(graph: GeometryGraph, settings: GeometrySettings) -> GeometryGraph:
    """Annotate features and propose alternatives without altering source edges."""
    network = graph.as_multigraph()
    cycles = _cycle_basis(graph)
    cycle_edges = {item for cycle in cycles for item in cycle}
    regions = _regions(graph)
    region_edges = {item for region in regions for item in region.edge_ids}
    overrides = settings.importance_overrides
    known = {node.id for node in graph.nodes} | {edge.id for edge in graph.edges}
    unknown = overrides.keys() - known
    if unknown:
        raise ValueError(
            f"Importance overrides refer to unknown features: {', '.join(sorted(unknown))}"
        )
    nodes = tuple(
        node.model_copy(
            update={
                "importance": overrides.get(
                    node.id, min(1.0, 0.40 + 0.12 * network.degree(node.id))
                )
            }
        )
        for node in graph.nodes
    )
    edges = tuple(
        edge.model_copy(
            update={
                "importance": overrides.get(
                    edge.id,
                    min(
                        1.0,
                        0.25
                        + min(0.40, LineString(edge.points).length)
                        + 0.12 * bool(edge.landmarks)
                        + 0.12 * (edge.id in cycle_edges)
                        + 0.1 * (edge.id in region_edges),
                    ),
                )
            }
        )
        for edge in graph.edges
    )
    component_count = nx.number_connected_components(network)
    return graph.model_copy(
        update={
            "nodes": nodes,
            "edges": edges,
            "components": component_count,
            "cycle_rank": len(edges) - len(nodes) + component_count,
            "cycle_basis": cycles,
            "regions": regions,
            "symmetry": _symmetry(graph, network) if settings.detect_symmetry else (),
            "bridge_candidates": _bridges(graph, network)
            if settings.generate_bridge_candidates
            else (),
        }
    )
