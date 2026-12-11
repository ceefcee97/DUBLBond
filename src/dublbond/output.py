"""Rendering and round-trip-checked baseline exports."""

import io
import json
from dataclasses import asdict
from math import dist
from pathlib import Path
from typing import Literal

import resvg_py
from PIL import Image
from rdkit import Chem
from rdkit.Chem import rdDepictor
from rdkit.Chem.Draw import rdMolDraw2D

from .generation import Outline

type Layout = Literal["artistic", "conventional"]
type MolVersion = Literal["V3000", "V2000"]


class MoleculeExportError(ValueError):
    """The selected chemical format could not safely represent the candidate."""


def _layout(candidate: Outline, layout: Layout) -> Chem.Mol:
    mol = candidate.molecule.as_rdkit()
    if layout == "conventional":
        rdDepictor.Compute2DCoords(mol)
    return mol


def render_molecule(candidate: Outline, *, layout: Layout = "artistic", pixels: int = 640) -> str:
    """Render an independent molecular drawing as SVG for the chosen layout."""
    if not 1 <= pixels <= 10_000:
        raise ValueError("Image canvas must be between 1 and 10,000 pixels per side.")
    molecule = _layout(candidate, layout)
    drawing = rdMolDraw2D.MolDraw2DSVG(pixels, pixels)
    options = drawing.drawOptions()
    options.flagCloseContactsDist = -1
    options.maxFontSize = max(10, round(pixels * 0.03))
    drawing.DrawMolecule(molecule)
    drawing.FinishDrawing()
    return str(drawing.GetDrawingText())


def artwork_bytes(
    candidate: Outline, format: Literal["svg", "png"], *, layout: Layout, dpi: int = 300
) -> bytes:
    """Encode baseline artwork in a supported format."""
    svg = render_molecule(candidate, layout=layout)
    if format == "svg":
        return svg.encode("utf-8")
    png = resvg_py.svg_to_bytes(svg_string=svg, skip_system_fonts=True)
    output = io.BytesIO()
    with Image.open(io.BytesIO(png)) as image:
        image.save(output, format="PNG", dpi=(dpi, dpi))
    return output.getvalue()


def molecule_bytes(
    candidate: Outline,
    format: Literal["smiles", "mol", "json"],
    *,
    layout: Layout = "artistic",
    molfile_version: MolVersion = "V3000",
) -> bytes:
    """Encode graph and provenance, or verify chemical identity on MOL readback."""
    report = candidate.molecule.report
    if format == "smiles":
        return ((report.canonical_smiles or "") + "\n").encode()
    if format == "json":
        payload = {
            "schema_version": 1,
            "mode": candidate.mode,
            "fragments": candidate.fragment_ids,
            "seed": candidate.seed,
            "molecule": candidate.molecule.graph.model_dump(mode="json"),
            "validation": report.model_dump(mode="json"),
            "geometry": candidate.source.model_dump(mode="json"),
            "node_atoms": dict(candidate.node_atoms),
            "edge_traces": {key: asdict(trace) for key, trace in candidate.edge_traces.items()},
            "topology_changes": [asdict(change) for change in candidate.changes],
        }
        return (json.dumps(payload, indent=2, allow_nan=False) + "\n").encode()
    molecule = _layout(candidate, layout)
    block = str(Chem.MolToMolBlock(molecule, forceV3000=molfile_version == "V3000"))
    restored = Chem.MolFromMolBlock(block, removeHs=False)
    if (
        restored is None
        or molfile_version not in block.splitlines()[3]
        or Chem.MolToSmiles(restored, isomericSmiles=True) != report.canonical_smiles
    ):
        raise MoleculeExportError(
            "MOL export could not preserve identity or the requested version. Try conventional V3000 coordinates."
        )
    before, after = molecule.GetConformer(), restored.GetConformer()
    tolerance = 1e-4 if molfile_version == "V2000" else 1e-5
    if any(
        dist(tuple(before.GetAtomPosition(i)), tuple(after.GetAtomPosition(i))) > tolerance
        for i in range(molecule.GetNumAtoms())
    ):
        raise MoleculeExportError("MOL export exceeded the allowed coordinate precision loss.")
    return block.encode()


def export_artwork(candidate: Outline, path: Path | str, *, layout: Layout = "artistic") -> Path:
    """Write a new SVG or PNG file from an actual molecular candidate."""
    target = Path(path)
    match target.suffix.lower():
        case ".svg":
            data = artwork_bytes(candidate, "svg", layout=layout)
        case ".png":
            data = artwork_bytes(candidate, "png", layout=layout)
        case _:
            raise ValueError("Artwork export requires .svg or .png.")
    with target.open("xb") as stream:
        stream.write(data)
    return target


def export_molecule(candidate: Outline, path: Path | str, *, layout: Layout = "artistic") -> Path:
    """Write a new MOL, SMILES, or JSON file from an actual molecular candidate."""
    target = Path(path)
    match target.suffix.lower():
        case ".mol":
            data = molecule_bytes(candidate, "mol", layout=layout)
        case ".smi" | ".smiles":
            data = molecule_bytes(candidate, "smiles")
        case ".json":
            data = molecule_bytes(candidate, "json")
        case _:
            raise ValueError("Molecular export requires .mol, .smi, .smiles, or .json.")
    with target.open("xb") as stream:
        stream.write(data)
    return target
