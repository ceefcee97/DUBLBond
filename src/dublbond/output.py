"""Safe artwork and chemical export from a validated, immutable candidate."""

import io
import json
from dataclasses import asdict
from math import dist
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

import resvg_py
from PIL import Image
from rdkit import Chem

from .config import ExportFormat, ExportSettings, RenderingSettings
from .generation import Outline
from .rendering import add_display_hydrogens, depict, layout_copy

type Layout = Literal["artistic", "conventional"]
type MolVersion = Literal["V3000", "V2000"]
type MoleculeFormat = Literal["smiles", "cxsmiles", "mol", "sdf", "json"]
EXTENSIONS = {
    "svg": "svg",
    "png": "png",
    "mol": "mol",
    "sdf": "sdf",
    "smiles": "smi",
    "cxsmiles": "cxsmiles",
    "json": "json",
}


class FileExport(TypedDict):
    file: str
    success: bool
    error: NotRequired[str]


class BatchExport(TypedDict):
    schema_version: int
    items: list[FileExport]


class MoleculeExportError(ValueError):
    """The requested format could not safely represent the candidate."""


def _style(settings: RenderingSettings | None, layout: Layout | None) -> RenderingSettings:
    settings = settings if settings is not None else RenderingSettings()
    return settings.model_copy(update={"layout": layout}) if layout is not None else settings


def render_molecule(
    candidate: Outline,
    *,
    layout: Layout | None = None,
    pixels: int = 640,
    settings: RenderingSettings | None = None,
    interactive: bool = False,
    font_file: Path | None = None,
) -> str:
    """Return styled SVG artwork for the chosen coordinate view."""
    return depict(
        candidate,
        _style(settings, layout),
        width=pixels,
        height=pixels,
        interactive=interactive,
        font_file=font_file,
    ).svg


def artwork_bytes(
    candidate: Outline,
    format: Literal["svg", "png"],
    *,
    layout: Layout | None = None,
    dpi: int = 300,
    settings: RenderingSettings | None = None,
    dimensions: tuple[int, int] = (640, 640),
) -> bytes:
    """Encode styled artwork at an exact canvas size and PNG density."""
    width, height = dimensions
    export = ExportSettings(dpi=dpi, width_pixels=width, height_pixels=height)
    width, height = export.dimensions()
    svg = depict(candidate, _style(settings, layout), width=width, height=height).svg
    if format == "svg":
        return svg.encode("utf-8")
    png = resvg_py.svg_to_bytes(svg_string=svg, width=width, height=height, skip_system_fonts=True)
    output = io.BytesIO()
    with Image.open(io.BytesIO(png)) as image:
        image.save(output, format="PNG", dpi=(dpi, dpi))
    return output.getvalue()


def _smiles(molecule: Chem.Mol) -> str:
    return str(Chem.MolToSmiles(molecule, isomericSmiles=True))


def _read_smiles(text: str) -> Chem.Mol:
    params = Chem.SmilesParserParams()
    params.removeHs = False
    params.parseName = False
    result = Chem.MolFromSmiles(text, params)
    if result is None:
        raise MoleculeExportError("RDKit could not read the written SMILES representation.")
    return result


def _require_identity(original: Chem.Mol, restored: Chem.Mol | None) -> None:
    if restored is None or _smiles(original) != _smiles(restored):
        raise MoleculeExportError(
            "The output format changed molecular identity. Try conventional V3000 coordinates."
        )


def _check_positions(
    before: Chem.Mol,
    after: Chem.Mol,
    indices: tuple[int, ...],
    tolerance: float,
) -> None:
    if (
        len(indices) != before.GetNumAtoms()
        or len(indices) != after.GetNumAtoms()
        or set(indices) != set(range(len(indices)))
    ):
        raise MoleculeExportError("The exported atom mapping is incomplete.")
    if not (before.GetNumConformers() and after.GetNumConformers()):
        raise MoleculeExportError("The exported coordinate view is missing.")
    original, reloaded = before.GetConformer(), after.GetConformer()
    if any(
        dist(tuple(original.GetAtomPosition(i)), tuple(reloaded.GetAtomPosition(j))) > tolerance
        for i, j in enumerate(indices)
    ):
        raise MoleculeExportError("The output format exceeded the coordinate precision tolerance.")


def _molblock(molecule: Chem.Mol, version: MolVersion) -> str:
    if version == "V2000" and max(molecule.GetNumAtoms(), molecule.GetNumBonds()) > 999:
        raise MoleculeExportError("V2000 supports at most 999 atoms and bonds. Use V3000.")
    block = str(Chem.MolToMolBlock(molecule, forceV3000=version == "V3000"))
    if version not in block.splitlines()[3]:
        raise MoleculeExportError("The MOL writer could not use the requested format version.")
    restored = Chem.MolFromMolBlock(block, removeHs=False)
    _require_identity(molecule, restored)
    _check_positions(
        molecule,
        restored,
        tuple(range(molecule.GetNumAtoms())),
        1e-4 if version == "V2000" else 1e-5,
    )
    return block


def _cxsmiles(molecule: Chem.Mol) -> str:
    flags = (
        Chem.CXSmilesFields.CX_COORDS
        | Chem.CXSmilesFields.CX_ATOM_PROPS
        | Chem.CXSmilesFields.CX_RADICALS
        | Chem.CXSmilesFields.CX_BOND_CFG
    )
    text = str(Chem.MolToCXSmiles(molecule, Chem.SmilesWriteParams(), flags))
    restored = _read_smiles(text)
    _require_identity(molecule, restored)
    if any(not atom.HasProp("dublbond_id") for atom in restored.GetAtoms()):
        raise MoleculeExportError("CXSMILES lost the stable atom mapping.")
    mapping = {atom.GetProp("dublbond_id"): atom.GetIdx() for atom in restored.GetAtoms()}
    try:
        indices = tuple(mapping[atom.GetProp("dublbond_id")] for atom in molecule.GetAtoms())
    except KeyError as exc:
        raise MoleculeExportError("CXSMILES changed the stable atom mapping.") from exc
    _check_positions(molecule, restored, indices, 1e-5)
    return text


def molecule_bytes(
    candidate: Outline,
    format: MoleculeFormat,
    *,
    layout: Layout = "artistic",
    molfile_version: MolVersion = "V3000",
    explicit_hydrogens: bool = False,
    include_metadata: bool = False,
) -> bytes:
    """Encode a chemical format and verify identity on readback."""
    report = candidate.molecule.report
    if not report.valid or report.canonical_smiles is None:
        raise MoleculeExportError("Only validated molecules may be exported.")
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

    molecule = layout_copy(candidate, layout)
    if explicit_hydrogens:
        molecule = add_display_hydrogens(molecule)
    if format == "smiles":
        canonical = _smiles(molecule)
        _require_identity(molecule, _read_smiles(canonical))
        return (canonical + "\n").encode("utf-8")
    if format == "cxsmiles":
        return (_cxsmiles(molecule) + "\n").encode("utf-8")
    block = _molblock(molecule, molfile_version)
    if format == "mol":
        return block.encode("utf-8")
    tags = ""
    if include_metadata:
        tags = (
            f">  <DUBLBOND_SEED>\n{candidate.seed}\n\n>  <DUBLBOND_FORMULA>\n{report.formula}\n\n"
        )
    record = (block + tags + "$$$$\n").encode("utf-8")
    records = list(Chem.ForwardSDMolSupplier(io.BytesIO(record), removeHs=False))
    _require_identity(molecule, records[0] if len(records) == 1 else None)
    return record


def _write_new(target: Path, data: bytes) -> Path:
    with target.open("xb") as stream:
        try:
            stream.write(data)
        except OSError:
            stream.close()
            target.unlink(missing_ok=True)
            raise
    return target


def export_artwork(
    candidate: Outline,
    path: Path | str,
    *,
    layout: Layout | None = None,
    settings: RenderingSettings | None = None,
    export: ExportSettings | None = None,
) -> Path:
    """Write a new SVG or PNG with configured display and print settings."""
    target = Path(path)
    requested = export if export is not None else ExportSettings()
    if target.suffix.lower() not in {".svg", ".png"}:
        raise ValueError("Artwork export requires .svg or .png.")
    format: Literal["svg", "png"] = "svg" if target.suffix.lower() == ".svg" else "png"
    return _write_new(
        target,
        artwork_bytes(
            candidate,
            format,
            layout=layout,
            dpi=requested.dpi,
            settings=settings,
            dimensions=requested.dimensions(),
        ),
    )


def export_molecule(
    candidate: Outline,
    path: Path | str,
    *,
    layout: Layout = "artistic",
    export: ExportSettings | None = None,
) -> Path:
    """Write a new MOL, SDF, SMILES, CXSMILES, or JSON file."""
    target = Path(path)
    requested = export if export is not None else ExportSettings()
    format: MoleculeFormat
    match target.suffix.lower():
        case ".mol":
            format = "mol"
        case ".smi" | ".smiles":
            format = "smiles"
        case ".cxsmiles" | ".cxsm":
            format = "cxsmiles"
        case ".sdf":
            format = "sdf"
        case ".json":
            format = "json"
        case _:
            raise ValueError("Molecular export requires .mol, .smi, .cxsmiles, .sdf, or .json.")
    return _write_new(
        target,
        molecule_bytes(
            candidate,
            format,
            layout=layout,
            molfile_version=requested.molfile_version,
            explicit_hydrogens=requested.explicit_hydrogens,
            include_metadata=requested.include_metadata,
        ),
    )


def export_batch(
    candidates: tuple[Outline, ...],
    directory: Path,
    formats: tuple[ExportFormat, ...],
    *,
    rendering: RenderingSettings | None = None,
    export: ExportSettings | None = None,
) -> BatchExport:
    """Export selected candidates independently and report each completed or failed file."""
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / "export-manifest.json"
    if manifest.exists():
        raise FileExistsError("An export manifest already exists in the selected directory.")
    style = _style(rendering, None)
    items: list[FileExport] = []
    for index, candidate in enumerate(candidates, start=1):
        for format in formats:
            name = f"candidate-{index:03}.{EXTENSIONS[format]}"
            target = directory / name
            try:
                if format in {"png", "svg"}:
                    export_artwork(candidate, target, settings=style, export=export)
                else:
                    export_molecule(candidate, target, layout=style.layout, export=export)
            except (OSError, ValueError) as exc:
                items.append({"file": name, "success": False, "error": str(exc)})
            else:
                items.append({"file": name, "success": True})
    report: BatchExport = {"schema_version": 1, "items": items}
    _write_new(
        directory / "export-manifest.json", (json.dumps(report, indent=2) + "\n").encode("utf-8")
    )
    return report


def export_sdf(
    candidates: tuple[Outline, ...],
    path: Path | str,
    *,
    layout: Layout = "conventional",
    export: ExportSettings | None = None,
) -> Path:
    """Write multiple validated structures as one SDF, atomically at the file level."""
    if not candidates:
        raise ValueError("A multi-structure SDF requires at least one candidate.")
    target = Path(path)
    if target.suffix.lower() != ".sdf":
        raise ValueError("Multi-structure output requires an .sdf extension.")
    requested = export if export is not None else ExportSettings()
    records = [
        molecule_bytes(
            candidate,
            "sdf",
            layout=layout,
            molfile_version=requested.molfile_version,
            explicit_hydrogens=requested.explicit_hydrogens,
            include_metadata=requested.include_metadata,
        )
        for candidate in candidates
    ]
    return _write_new(target, b"".join(records))
