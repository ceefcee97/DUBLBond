"""Generate real direct molecular examples from canonical M2 fixtures."""

import argparse
import json
import math
from dataclasses import asdict
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, tostring

from benchmarks.fixtures.manual import DESIGNS, design
from dublbond.generation import Outline, generate_outline


def render_lines(outline: Outline) -> str:
    """Draw the baseline's actual bonds and isolated atoms in artistic coordinates."""
    graph = outline.molecule.graph
    low_x = min(x for x, _ in graph.coordinates)
    high_y = max(y for _, y in graph.coordinates)
    width = max(x for x, _ in graph.coordinates) - low_x
    height = high_y - min(y for _, y in graph.coordinates)
    scale = 440 / (max(width, height) or 1)
    left = (500 - width * scale) / 2
    top = (500 - height * scale) / 2
    positions = {
        atom.id: ((x - low_x) * scale + left, (high_y - y) * scale + top)
        for atom, (x, y) in zip(graph.atoms, graph.coordinates, strict=True)
    }
    svg = Element(
        "svg", xmlns="http://www.w3.org/2000/svg", viewBox="0 0 500 500", width="500", height="500"
    )
    SubElement(svg, "rect", width="500", height="500", fill="white")
    strokes = SubElement(
        svg, "g", stroke="#17212b", attrib={"stroke-width": "2.6", "stroke-linecap": "round"}
    )
    bonded = set()
    for bond in graph.bonds:
        x1, y1 = positions[bond.start]
        x2, y2 = positions[bond.end]
        SubElement(
            strokes,
            "line",
            id=bond.id,
            x1=f"{x1:.4f}",
            y1=f"{y1:.4f}",
            x2=f"{x2:.4f}",
            y2=f"{y2:.4f}",
        )
        bonded.update((bond.start, bond.end))
    for atom in graph.atoms:
        if atom.id not in bonded:
            x, y = positions[atom.id]
            SubElement(
                svg,
                "text",
                id=atom.id,
                x=f"{x:.4f}",
                y=f"{y:.4f}",
                attrib={
                    "text-anchor": "middle",
                    "dominant-baseline": "central",
                    "font-family": "sans-serif",
                    "font-size": "14",
                },
            ).text = atom.element
    return tostring(svg, encoding="unicode") + "\n"


def generate_examples(output: Path) -> None:
    """Write real SVG, ordered graph data, and SMILES for the fixed-seed fixture set."""
    output.mkdir(parents=True, exist_ok=True)
    for name in DESIGNS:
        outline = generate_outline(
            design(name), seed=42, resolution=0.6, connectivity="preserve_components"
        )
        report = outline.molecule.report
        assert report.valid and report.canonical_smiles
        data = {
            "fixture": name,
            "seed": outline.seed,
            "molecule": outline.molecule.graph.model_dump(mode="json"),
            "validation": report.model_dump(mode="json"),
            "source": outline.source.model_dump(mode="json"),
            "node_atoms": dict(outline.node_atoms),
            "edge_traces": {key: asdict(trace) for key, trace in outline.edge_traces.items()},
            "topology_changes": [asdict(change) for change in outline.changes],
        }
        (output / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        (output / f"{name}.svg").write_text(render_lines(outline), encoding="utf-8")
        (output / f"{name}.smi").write_text(report.canonical_smiles + "\n", encoding="utf-8")
        assert all(
            math.isfinite(x) and math.isfinite(y) for x, y in outline.molecule.graph.coordinates
        )
        print(
            f"{name:14} {report.heavy_atoms:3} atoms {report.components} components {report.canonical_smiles}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/artifacts/m2"))
    generate_examples(parser.parse_args().output)
