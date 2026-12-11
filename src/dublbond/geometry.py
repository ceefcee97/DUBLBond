"""Ordered source geometry and its equivalent NetworkX multigraph."""

from collections import Counter
from itertools import pairwise
from math import dist, isfinite
from typing import Annotated, Literal, Self

import networkx as nx
from pydantic import Field, model_validator

from .models import Point2D, SchemaModel, SchemaVersion, StableId


class GeometryNode(SchemaModel):
    """Junction, endpoint, loop anchor, or isolated point in normalized units."""

    id: StableId
    point: Point2D
    source_refs: tuple[str, ...] = ()
    importance: Annotated[float, Field(ge=0, le=1)] = 0.5


class GeometryEdge(SchemaModel):
    """Polyline with explicit endpoints, ordered protected samples, and provenance."""

    id: StableId
    start: StableId
    end: StableId
    points: Annotated[tuple[Point2D, ...], Field(min_length=2)]
    landmarks: tuple[int, ...] = ()
    source_refs: tuple[str, ...] = ()
    importance: Annotated[float, Field(ge=0, le=1)] = 0.5

    @model_validator(mode="after")
    def check_polyline(self) -> Self:
        if any(
            first == second or not isfinite(dist(first, second))
            for first, second in pairwise(self.points)
        ):
            raise ValueError("Each polyline segment must have positive, finite length.")
        if self.landmarks != tuple(sorted(set(self.landmarks))) or any(
            not 0 < index < len(self.points) - 1 for index in self.landmarks
        ):
            raise ValueError("Landmarks must be distinct, ordered interior indices.")
        return self


class IntersectionEvent(SchemaModel):
    """Detected vector crossing and an available disconnected interpretation."""

    point: Point2D
    path_ids: tuple[StableId, ...]
    kind: Literal["crossing", "junction", "overlap"]
    connected: bool
    alternative_available: bool
    pairings: tuple[tuple[StableId, StableId], ...] = ()


class Region(SchemaModel):
    """Enclosed planar face and source strokes on its boundary."""

    id: StableId
    area: Annotated[float, Field(gt=0)]
    perimeter: Annotated[float, Field(gt=0)]
    circularity: Annotated[float, Field(ge=0, le=1)]
    edge_ids: tuple[StableId, ...]
    parent_id: StableId | None = None


class Symmetry(SchemaModel):
    """A sampled source reflection with matching junction IDs."""

    axis: Literal["vertical", "horizontal"]
    position: float
    confidence: Annotated[float, Field(ge=0, le=1)]
    node_matches: tuple[tuple[StableId, StableId], ...]


class BridgeProposal(SchemaModel):
    """A possible added stroke between two distinct source components."""

    components: tuple[int, int]
    features: tuple[StableId, StableId]
    points: tuple[Point2D, Point2D]
    cost: Annotated[float, Field(gt=0)]
    reason: str


class GeometryGraph(SchemaModel):
    """Validated immutable multigraph data that permits parallel edges and geometric loops."""

    schema_version: SchemaVersion = 1
    nodes: Annotated[tuple[GeometryNode, ...], Field(min_length=1)]
    edges: tuple[GeometryEdge, ...] = ()
    intersections: tuple[IntersectionEvent, ...] = ()
    components: int | None = None
    cycle_rank: int | None = None
    cycle_basis: tuple[tuple[StableId, ...], ...] = ()
    regions: tuple[Region, ...] = ()
    symmetry: tuple[Symmetry, ...] = ()
    bridge_candidates: tuple[BridgeProposal, ...] = ()

    @model_validator(mode="after")
    def check_endpoints(self) -> Self:
        locations = {node.id: node.point for node in self.nodes}
        if len(locations) != len(self.nodes):
            raise ValueError("Geometry node IDs must be unique.")
        if any(count != 1 for count in Counter(edge.id for edge in self.edges).values()):
            raise ValueError("Geometry edge IDs must be unique.")
        for edge in self.edges:
            if (
                locations.get(edge.start) != edge.points[0]
                or locations.get(edge.end) != edge.points[-1]
            ):
                raise ValueError(f"Edge {edge.id} endpoints must match their node coordinates.")
        return self

    def as_multigraph(self) -> nx.MultiGraph:
        """Return an independent NetworkX graph with stable edge keys."""
        graph = nx.MultiGraph()
        for node in self.nodes:
            graph.add_node(node.id, geometry=node)
        for edge in self.edges:
            graph.add_edge(edge.start, edge.end, key=edge.id, geometry=edge)
        return graph
