"""Canonical geometric fixtures defined independently of image ingestion."""

import math

from dublbond.geometry import GeometryEdge, GeometryGraph, GeometryNode
from dublbond.models import Point2D

type Stroke = tuple[str, str, tuple[Point2D, ...], tuple[int, ...]]

DESIGNS = (
    "line",
    "circle",
    "square",
    "tee",
    "why",
    "cross",
    "six-way",
    "figure-eight",
    "parallel",
    "disconnected",
    "isolated",
)


def graph(nodes: dict[str, Point2D], strokes: tuple[Stroke, ...]) -> GeometryGraph:
    """Construct a fixture with stable edge IDs and explicit landmarks."""
    return GeometryGraph(
        nodes=tuple(
            GeometryNode(id=identifier, point=point) for identifier, point in nodes.items()
        ),
        edges=tuple(
            GeometryEdge(
                id=f"e{index}",
                start=start,
                end=end,
                points=(nodes[start], *interior, nodes[end]),
                landmarks=landmarks,
                source_refs=(f"stroke-{index}",),
            )
            for index, (start, end, interior, landmarks) in enumerate(strokes)
        ),
    )


def radial(degree: int) -> GeometryGraph:
    """Build a center with degree equally spaced radial spokes."""
    nodes = {"center": (0.5, 0.5)}
    endpoints = tuple(f"end-{i:02}" for i in range(degree))
    for i, identifier in enumerate(endpoints):
        theta = math.tau * i / degree
        nodes[identifier] = (0.5 + 0.49 * math.cos(theta), 0.5 + 0.49 * math.sin(theta))
    return graph(nodes, tuple(("center", endpoint, (), ()) for endpoint in endpoints))


def design(name: str) -> GeometryGraph:
    """Return one canonical geometric fixture."""
    if name == "line":
        return graph({"left": (0.0, 0.5), "right": (1.0, 0.5)}, (("left", "right", (), ()),))
    if name == "circle":
        arc = tuple(
            (0.5 + 0.5 * math.cos(math.tau * i / 32), 0.5 + 0.5 * math.sin(math.tau * i / 32))
            for i in range(1, 32)
        )
        return graph({"anchor": (1.0, 0.5)}, (("anchor", "anchor", arc, ()),))
    if name == "square":
        return graph(
            {"anchor": (0.0, 0.0)},
            (("anchor", "anchor", ((1.0, 0.0), (1.0, 1.0), (0.0, 1.0)), (1, 2, 3)),),
        )
    if name == "tee":
        nodes = {"center": (0.5, 0.8), "left": (0.0, 0.8), "right": (1.0, 0.8), "down": (0.5, 0.0)}
        return graph(nodes, tuple(("center", end, (), ()) for end in ("left", "right", "down")))
    if name in {"why", "cross", "six-way"}:
        return radial({"why": 3, "cross": 4, "six-way": 6}[name])
    if name == "figure-eight":
        return graph(
            {"center": (0.5, 0.5)},
            (
                ("center", "center", ((0.27, 0.76), (0.0, 0.5), (0.27, 0.24)), (1, 2, 3)),
                ("center", "center", ((0.73, 0.76), (1.0, 0.5), (0.73, 0.24)), (1, 2, 3)),
            ),
        )
    if name == "parallel":
        return graph(
            {"left": (0.0, 0.5), "right": (1.0, 0.5)},
            (
                ("left", "right", (), ()),
                ("left", "right", ((0.5, 0.9),), (1,)),
                ("left", "right", ((0.5, 0.1),), (1,)),
            ),
        )
    if name == "disconnected":
        return graph(
            {"a": (0.0, 0.4), "b": (0.45, 0.4), "c": (0.54, 0.4), "d": (1.0, 0.4)},
            (("a", "b", (), ()), ("c", "d", (), ())),
        )
    if name == "isolated":
        return graph({"point": (0.4, 0.6)}, ())
    raise ValueError(f"Unknown fixture {name}.")
