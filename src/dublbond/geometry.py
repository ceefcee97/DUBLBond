"""Ordered source geometry and its equivalent NetworkX multigraph."""

from collections import Counter
from itertools import pairwise
from math import dist, isfinite
from typing import Annotated, Self

import networkx as nx
from pydantic import Field, model_validator

from .models import Point2D, SchemaModel, SchemaVersion, StableId


class GeometryNode(SchemaModel):
    """Junction, endpoint, loop anchor, or isolated point in normalized units."""

    id: StableId
    point: Point2D
    source_refs: tuple[str, ...] = ()


class GeometryEdge(SchemaModel):
    """Polyline with explicit endpoints, ordered protected samples, and provenance."""

    id: StableId
    start: StableId
    end: StableId
    points: Annotated[tuple[Point2D, ...], Field(min_length=2)]
    landmarks: tuple[int, ...] = ()
    source_refs: tuple[str, ...] = ()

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


class GeometryGraph(SchemaModel):
    """Validated immutable multigraph data that permits parallel edges and geometric loops."""

    schema_version: SchemaVersion = 1
    nodes: Annotated[tuple[GeometryNode, ...], Field(min_length=1)]
    edges: tuple[GeometryEdge, ...] = ()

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
