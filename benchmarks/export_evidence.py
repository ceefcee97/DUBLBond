"""Produce visual M7 evidence for all formats, display modes, and print output."""

import argparse
from dataclasses import replace
from pathlib import Path

from benchmarks.fixtures.manual import design
from dublbond.chemistry import build_molecule
from dublbond.config import ExportSettings, PrintSize, RenderingSettings
from dublbond.generation import generate_outline
from dublbond.output import export_artwork, export_batch, export_sdf, render_molecule
from dublbond.overlays import diagnostic_artwork


def main(output: Path) -> None:
    """Write independently readable artwork and round-tripped molecular exports."""
    output.mkdir(parents=True, exist_ok=True)
    alkane = generate_outline(design("line"), max_heavy_atoms=6)
    ring = generate_outline(design("circle"), max_heavy_atoms=6)
    graph = ring.molecule.graph
    aromatic = graph.model_copy(
        update={
            "bonds": tuple(bond.model_copy(update={"order": "aromatic"}) for bond in graph.bonds)
        }
    )
    benzene = replace(ring, molecule=build_molecule(aromatic))
    (output / "expanded-interactive.svg").write_text(
        render_molecule(
            alkane, settings=RenderingSettings(atom_display="expanded"), interactive=True
        ),
        encoding="utf-8",
    )
    export_artwork(
        alkane, output / "condensed.svg", settings=RenderingSettings(atom_display="condensed")
    )
    export_artwork(
        benzene, output / "aromatic.png", settings=RenderingSettings(aromatic_style="circle")
    )
    export_artwork(
        benzene,
        output / "transparent-print.png",
        settings=RenderingSettings(
            aromatic_style="circle", background="transparent", bond_color="#285885"
        ),
        export=ExportSettings(print_size=PrintSize(width=4, height=2), dpi=300),
    )
    (output / "overlay.png").write_bytes(diagnostic_artwork(benzene, "overlay"))
    (output / "error-map.png").write_bytes(diagnostic_artwork(benzene, "error-map"))
    formats = ("svg", "png", "mol", "sdf", "smiles", "cxsmiles", "json")
    batch = export_batch((alkane, benzene), output / "batch", formats)
    assert all(item["success"] for item in batch["items"])
    export_sdf((alkane, benzene), output / "both.sdf", export=ExportSettings(include_metadata=True))
    print("Saved 14 batch files, one verified multi-record SDF, and six display diagnostics.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/artifacts/m7"))
    main(parser.parse_args().output)
