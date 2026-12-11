"""Produce an inspectable ordered graph and validation report from the M1 core."""

import json
from pathlib import Path

from dublbond import AtomSpec, BondSpec, OrderedGraph
from dublbond.chemistry import build_molecule


def main() -> None:
    graph = OrderedGraph(
        atoms=(
            AtomSpec(id="oxygen", element="O"),
            AtomSpec(id="methene", element="C"),
            AtomSpec(id="methyl", element="C"),
        ),
        bonds=(
            BondSpec(id="first", start="oxygen", end="methene"),
            BondSpec(id="second", start="methene", end="methyl"),
        ),
        coordinates=((0.0, 0.1), (0.3, 0.9), (1.0, 0.6)),
    )
    built = build_molecule(graph)
    directory = Path("benchmarks/artifacts/m1")
    directory.mkdir(parents=True, exist_ok=True)
    report = {
        "graph": built.graph.model_dump(mode="json"),
        "validation": built.report.model_dump(mode="json"),
        "atom_indices": dict(built.atom_indices),
        "bond_indices": dict(built.bond_indices),
    }
    (directory / "ethanol.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(built.report.canonical_smiles, built.report.formula)


if __name__ == "__main__":
    main()
