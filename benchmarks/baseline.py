"""Run the M4 converter on required original SVG, PNG, and JPEG examples."""

import argparse
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from shapely.geometry import LineString, Point
from shapely.ops import unary_union

from dublbond import load_config
from dublbond.api import generate
from dublbond.output import export_artwork, export_molecule

EXAMPLES = {
    "line": "horizontal",
    "heart": "heart",
    "mountains": "mountains",
    "six-way": "six-way",
    "disconnected": "near-touch",
    "butterfly": "butterfly",
}
SETTINGS = """generation:
  mode: outline
  palette: hydrocarbon
  connectivity: preserve_components
  num_candidates: 1
  random_seed: 42
"""


def measure(corpus: Path, output: Path) -> None:
    """Record real chemical identities and normalized source-to-bond distances."""
    output.mkdir(parents=True, exist_ok=True)
    config = load_config(SETTINGS)
    rows = []
    for label, design in EXAMPLES.items():
        for suffix in (".svg", "-512.png", "-512.jpg"):
            input_path = corpus / f"{design}{suffix}"
            subdir = output / label / input_path.suffix.lstrip(".")
            subdir.mkdir(parents=True, exist_ok=True)
            target = subdir / f"input{input_path.suffix}"
            target.write_bytes(input_path.read_bytes())
            start = perf_counter()
            result = generate(target, config=config, optimize=False)
            candidate = result.best_candidate
            if candidate is None:
                raise RuntimeError(f"{target} produced no valid outline: {result.diagnostics}")
            for name in ("artwork.svg", "artwork.png"):
                export_artwork(candidate, subdir / name)
            for name in ("molecule.smi", "molecule.mol", "molecule.json"):
                export_molecule(candidate, subdir / name)
            molecule = candidate.molecule.graph
            points = {
                atom.id: point
                for atom, point in zip(molecule.atoms, molecule.coordinates, strict=True)
            }
            ink = unary_union(
                [LineString((points[bond.start], points[bond.end])) for bond in molecule.bonds]
            )
            # Equal-distance fractions per source edge provide a reproducible numeric layout check.
            samples = []
            for edge in result.geometry.edges:
                source = LineString(edge.points)
                count = max(2, round(source.length / 0.005))
                samples.extend(
                    source.interpolate(index / (count - 1), normalized=True)
                    for index in range(count)
                )
            samples.extend(
                Point(node.point)
                for node in result.geometry.nodes
                if not any(node.id in (edge.start, edge.end) for edge in result.geometry.edges)
            )
            distances = [float(ink.distance(sample)) for sample in samples]
            row = {
                "design": label,
                "input": str(target.relative_to(output)),
                "canonical_smiles": candidate.molecule.report.canonical_smiles,
                "atoms": candidate.molecule.report.heavy_atoms,
                "geometry_components": result.geometry.components,
                "molecular_components": candidate.molecule.report.components,
                "source_to_bond_mean": sum(distances) / len(distances),
                "source_to_bond_max": max(distances),
                "seconds_including_exports": perf_counter() - start,
            }
            rows.append(row)
            print(
                f"{label:14} {input_path.suffix:4} {row['atoms']:3} atoms distance {row['source_to_bond_mean']:.4f}"
            )
    report = {
        "schema_version": 1,
        "fixture_manifest_version": 1,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "rdkit": version("rdkit"),
        "config": config.model_dump(mode="json"),
        "cases": rows,
    }
    (output / "baseline.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=Path("benchmarks/artifacts/m3/corpus"))
    parser.add_argument("--output", type=Path, default=Path("benchmarks/artifacts/m4"))
    args = parser.parse_args()
    measure(args.corpus, args.output)
