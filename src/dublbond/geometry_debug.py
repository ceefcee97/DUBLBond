"""Write opt-in geometry diagnostics using generated SVG and explicit graph data."""

from math import hypot
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

from .geometry import GeometryGraph


def write_geometry_debug(graph: GeometryGraph, output: Path) -> None:
    """Write graph JSON and a diagnostic SVG with source junctions and bridges."""
    output.mkdir(parents=True, exist_ok=True)
    network = graph.as_multigraph()
    svg = Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox="0 0 550 550")
    SubElement(svg, "rect", width="550", height="550", fill="white")
    group = SubElement(svg, "g", transform="translate(25 525) scale(500 -500)")
    for edge in graph.edges:
        SubElement(
            group,
            "polyline",
            attrib={
                "id": edge.id,
                "points": " ".join(f"{x:.8g},{y:.8g}" for x, y in edge.points),
                "stroke": "#18263b",
                "stroke-width": "0.003",
                "fill": "none",
            },
        )
    for bridge in graph.bridge_candidates:
        (x1, y1), (x2, y2) = bridge.points
        if hypot(x2 - x1, y2 - y1) > 0:
            SubElement(
                group,
                "line",
                attrib={
                    "x1": str(x1),
                    "y1": str(y1),
                    "x2": str(x2),
                    "y2": str(y2),
                    "stroke": "#4b5587",
                    "stroke-width": "0.002",
                    "stroke-dasharray": "0.012 0.008",
                },
            )
    for node in graph.nodes:
        degree = network.degree(node.id)
        color = "#c14124" if degree > 2 else "#19705f" if degree == 1 else "#4272a8"
        SubElement(
            group,
            "circle",
            attrib={
                "id": node.id,
                "cx": str(node.point[0]),
                "cy": str(node.point[1]),
                "r": "0.008",
                "fill": color,
            },
        )
    (output / "graph.svg").write_text(tostring(svg, encoding="unicode") + "\n", encoding="utf-8")
    (output / "graph.json").write_text(graph.model_dump_json(indent=2) + "\n", encoding="utf-8")
