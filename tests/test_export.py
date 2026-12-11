"""Exercise all export formats and keep display independent of molecular identity."""

import io
import json
from dataclasses import replace
from pathlib import Path
from xml.etree import ElementTree

import pytest
from PIL import Image
from rdkit import Chem

from benchmarks.fixtures.manual import design
from dublbond.chemistry import build_molecule
from dublbond.config import ExportSettings, PrintSize, RenderingSettings
from dublbond.generation import generate_outline
from dublbond.models import AtomSpec, BondSpec, OrderedGraph
from dublbond.output import (
    MoleculeExportError,
    artwork_bytes,
    export_batch,
    molecule_bytes,
    render_molecule,
)
from dublbond.overlays import diagnostic_artwork
from dublbond.rendering import add_display_hydrogens, depict


def test_all_seven_formats_and_print_dimensions() -> None:
    candidate = generate_outline(design("line"), max_heavy_atoms=5)
    export = ExportSettings(print_size=PrintSize(width=2.54, height=1.27, unit="cm"), dpi=300)
    assert export.dimensions() == (300, 150)
    settings = RenderingSettings(background="transparent", title="A & B", include_formula=True)
    png = artwork_bytes(
        candidate, "png", dimensions=export.dimensions(), dpi=export.dpi, settings=settings
    )
    with Image.open(io.BytesIO(png)) as image:
        assert image.size == (300, 150)
        assert image.info["dpi"][0] == pytest.approx(300, abs=0.01)
        assert image.mode == "RGBA" and image.getpixel((0, 0))[3] == 0

    svg = artwork_bytes(candidate, "svg", dimensions=export.dimensions(), settings=settings)
    assert ElementTree.fromstring(svg).attrib["width"] == "300px"
    smiles = molecule_bytes(candidate, "smiles").decode().strip()
    cx = molecule_bytes(candidate, "cxsmiles").decode().strip()
    assert Chem.MolToSmiles(Chem.MolFromSmiles(cx)) == smiles and "|" in cx
    mol = molecule_bytes(candidate, "mol", molfile_version="V2000").decode()
    assert "V2000" in mol and Chem.MolToSmiles(Chem.MolFromMolBlock(mol)) == smiles
    sdf = molecule_bytes(candidate, "sdf", include_metadata=True)
    records = list(Chem.ForwardSDMolSupplier(io.BytesIO(sdf)))
    assert len(records) == 1 and records[0].GetProp("DUBLBOND_SEED") == "42"
    assert Chem.MolToSmiles(records[0]) == smiles
    assert json.loads(molecule_bytes(candidate, "json"))["validation"]["canonical_smiles"] == smiles


def test_expanded_hydrogens_keep_coordinates_and_receive_hit_targets() -> None:
    candidate = generate_outline(design("line"), max_heavy_atoms=4)
    molecule = candidate.molecule.as_rdkit()
    expanded = add_display_hydrogens(molecule)
    report = candidate.molecule.report
    assert expanded.GetNumAtoms() == report.heavy_atoms + report.hydrogens
    assert expanded.GetNumBonds() == molecule.GetNumBonds() + report.hydrogens
    for i in range(molecule.GetNumAtoms()):
        assert tuple(molecule.GetConformer().GetAtomPosition(i)) == tuple(
            expanded.GetConformer().GetAtomPosition(i)
        )
    rendered = depict(
        candidate, RenderingSettings(atom_display="expanded", font="roboto"), interactive=True
    )
    root = ElementTree.fromstring(rendered.svg)
    assert sum("data-atom-id" in el.attrib for el in root.iter()) == expanded.GetNumAtoms()
    assert sum("data-bond-id" in el.attrib for el in root.iter()) == expanded.GetNumBonds()
    condensed = render_molecule(
        candidate,
        settings=RenderingSettings(
            atom_display="condensed", color_scheme="custom", element_colors={"C": "#123456"}
        ),
    )
    assert "#123456" in condensed
    assert candidate.molecule.report.canonical_smiles == "CCCC"


def test_aromatic_circle_only_for_suitable_rings() -> None:
    source = design("circle")
    candidate = generate_outline(source, max_heavy_atoms=6, resolution=1)
    graph = candidate.molecule.graph
    aromatic = graph.model_copy(
        update={
            "bonds": tuple(bond.model_copy(update={"order": "aromatic"}) for bond in graph.bonds)
        }
    )
    ring = replace(candidate, molecule=build_molecule(aromatic))
    styled = depict(ring, RenderingSettings(aromatic_style="circle"))
    assert "aromatic-circle" in styled.svg and not styled.diagnostics

    template = Chem.MolFromSmiles("c1ccc2ccccc2c1")
    from rdkit.Chem import rdDepictor

    rdDepictor.Compute2DCoords(template)
    ordered = OrderedGraph(
        atoms=tuple(AtomSpec(id=f"a{i}", element="C") for i in range(template.GetNumAtoms())),
        bonds=tuple(
            BondSpec(
                id=f"b{bond.GetIdx()}",
                start=f"a{bond.GetBeginAtomIdx()}",
                end=f"a{bond.GetEndAtomIdx()}",
                order="aromatic",
            )
            for bond in template.GetBonds()
        ),
        coordinates=tuple(
            (float(x), float(y)) for x, y, _ in template.GetConformer().GetPositions()
        ),
    )
    fused = replace(candidate, molecule=build_molecule(ordered))
    fallback = depict(fused, RenderingSettings(aromatic_style="circle"))
    assert "aromatic-circle" not in fallback.svg
    assert fallback.diagnostics[0].code == "aromatic_circle_fallback"


def test_stereo_unsafe_artistic_mol_fails_with_safe_conventional_output() -> None:
    candidate = generate_outline(design("line"), max_heavy_atoms=4)
    graph = OrderedGraph(
        atoms=(
            AtomSpec(id="a", element="F"),
            AtomSpec(id="b", element="C"),
            AtomSpec(id="c", element="C"),
            AtomSpec(id="d", element="F"),
        ),
        bonds=(
            BondSpec(id="1", start="a", end="b"),
            BondSpec(
                id="2", start="b", end="c", order="double", stereo="E", stereo_references=("a", "d")
            ),
            BondSpec(id="3", start="c", end="d"),
        ),
        coordinates=((-1, 1), (0, 0), (1, 0), (2, 1)),
    )
    explicit = replace(candidate, molecule=build_molecule(graph))
    assert any(
        item.code == "artistic_stereo_ambiguous"
        for item in depict(explicit, RenderingSettings()).diagnostics
    )
    with pytest.raises(MoleculeExportError, match="identity"):
        molecule_bytes(explicit, "mol")
    assert "F/C=C/F" in molecule_bytes(explicit, "cxsmiles").decode()
    mol = molecule_bytes(explicit, "mol", layout="conventional").decode()
    assert Chem.MolToSmiles(Chem.MolFromMolBlock(mol)) == "F/C=C/F"


def test_batch_collision_leaves_other_outputs_and_error_map_reports_both_directions(
    tmp_path: Path,
) -> None:
    candidate = generate_outline(design("line"), max_heavy_atoms=2)
    (tmp_path / "candidate-001.svg").write_text("sentinel")
    report = export_batch((candidate,), tmp_path, ("svg", "smiles", "json"))
    assert (tmp_path / "candidate-001.svg").read_text() == "sentinel"
    assert sum(item["success"] for item in report["items"]) == 2
    moved = candidate.molecule.graph.model_copy(update={"coordinates": ((0.0, 0.75), (1.0, 0.75))})
    shifted = replace(candidate, molecule=build_molecule(moved))
    error = diagnostic_artwork(shifted, "error-map", pixels=128)
    with Image.open(io.BytesIO(error)) as image:
        colors = set(image.get_flattened_data())
    assert {(197, 54, 33), (33, 106, 197)} <= colors
    with pytest.raises(ValueError, match="megapixels"):
        ExportSettings(width_pixels=20_000, height_pixels=20_000)


def test_exported_isotope_and_explicit_hydrogens_preserve_chemical_identity(tmp_path: Path) -> None:
    from dublbond.output import export_sdf

    parent = generate_outline(design("line"), max_heavy_atoms=2)
    graph = OrderedGraph(
        atoms=(AtomSpec(id="c", element="C"), AtomSpec(id="d", element="H", isotope=2)),
        bonds=(BondSpec(id="b", start="c", end="d"),),
        coordinates=((0, 0), (1, 0)),
    )
    isotope = replace(parent, molecule=build_molecule(graph))
    block = molecule_bytes(isotope, "mol", explicit_hydrogens=True)
    loaded = Chem.MolFromMolBlock(block.decode(), removeHs=False)
    assert loaded.GetNumAtoms() == 5
    assert Chem.MolToSmiles(Chem.RemoveHs(loaded)) == "[2H]C"
    cx = molecule_bytes(isotope, "cxsmiles", explicit_hydrogens=True).decode()
    params = Chem.SmilesParserParams()
    params.removeHs = False
    assert Chem.MolFromSmiles(cx, params).GetNumAtoms() == 5
    file = export_sdf(
        (parent, isotope), tmp_path / "two.sdf", export=ExportSettings(include_metadata=True)
    )
    assert len([record for record in Chem.SDMolSupplier(str(file)) if record is not None]) == 2
