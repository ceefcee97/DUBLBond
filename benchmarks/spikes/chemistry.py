"""Probe RDKit behavior with manually constructed artistic coordinates."""

import argparse
import json
import math
from pathlib import Path

from rdkit import Chem, rdBase
from rdkit.Chem import rdDepictor
from rdkit.Chem.Draw import rdMolDraw2D
from rdkit.Geometry import Point3D


def set_2d(mol: Chem.Mol, points: tuple[tuple[float, float], ...]) -> None:
    """Assign ordered 2D coordinates and stable atom labels."""
    assert len(points) == mol.GetNumAtoms()
    conformer = Chem.Conformer(len(points))
    conformer.Set3D(False)
    for index, (x, y) in enumerate(points):
        conformer.SetAtomPosition(index, Point3D(x, y, 0))
        mol.GetAtomWithIdx(index).SetProp("stable_id", f"atom-{index}")
    mol.RemoveAllConformers()
    mol.AddConformer(conformer)


def positions_by_id(mol: Chem.Mol) -> dict[str, tuple[float, float]]:
    conformer = mol.GetConformer()
    return {
        atom.GetProp("stable_id"): (
            conformer.GetAtomPosition(atom.GetIdx()).x,
            conformer.GetAtomPosition(atom.GetIdx()).y,
        )
        for atom in mol.GetAtoms()
    }


def make_manual_molecule() -> Chem.Mol:
    """Build ethanol in a deliberate noncanonical atom order."""
    builder = Chem.RWMol()
    for element in ("O", "C", "C"):
        builder.AddAtom(Chem.Atom(element))
    builder.AddBond(0, 1, Chem.BondType.SINGLE)
    builder.AddBond(1, 2, Chem.BondType.SINGLE)
    mol = builder.GetMol()
    Chem.SanitizeMol(mol)
    set_2d(mol, ((-0.83, 0.02), (0.03, 0.05), (1.33, 0.10)))
    return mol


def assemble_fragment() -> Chem.Mol:
    """Cap an optional single-bond port and zip the matched remaining pair."""
    fragment = Chem.RWMol(Chem.MolFromSmiles("[*:1]OCC[*:2]"))
    (cap,) = (atom for atom in fragment.GetAtoms() if atom.GetAtomMapNum() == 2)
    (attachment,) = cap.GetNeighbors()
    assert attachment.GetAtomicNum() == 6
    assert cap.GetBonds()[0].GetBondType() == Chem.BondType.SINGLE
    fragment.RemoveAtom(cap.GetIdx())
    Chem.SanitizeMol(fragment)

    partner = Chem.MolFromSmiles("[*:1]C")
    for prefix, template in (("a", fragment), ("b", partner)):
        for atom in template.GetAtoms():
            if atom.GetAtomicNum():
                atom.SetProp("stable_id", f"{prefix}-{atom.GetIdx()}")
    assembled = Chem.molzip(fragment, partner)
    Chem.SanitizeMol(assembled)
    assert all(atom.GetAtomicNum() > 0 and not atom.HasQuery() for atom in assembled.GetAtoms())
    ids = {atom.GetProp("stable_id") for atom in assembled.GetAtoms()}
    assert ids == {"a-1", "a-2", "a-3", "b-1"}
    assert Chem.MolToSmiles(assembled) == "CCOC"
    return assembled


def cxsmiles(mol: Chem.Mol) -> str:
    flags = Chem.CXSmilesFields.CX_COORDS | Chem.CXSmilesFields.CX_ATOM_PROPS
    return Chem.MolToCXSmiles(mol, Chem.SmilesWriteParams(), flags)


def compare_export(mol: Chem.Mol, kind: str) -> tuple[str, dict[str, object]]:
    """Measure round-trip chemical identity and maximum coordinate error."""
    expected = Chem.MolToSmiles(mol)
    if kind == "cxsmiles":
        text = cxsmiles(mol)
        reloaded = Chem.MolFromSmiles(text)
        if reloaded is None or not reloaded.GetNumConformers():
            return text, {"identity": False, "max_coordinate_error": None}
        before = positions_by_id(mol)
        after = positions_by_id(reloaded)
        pairs = ((before[key], after[key]) for key in before)
    else:
        text = Chem.MolToMolBlock(mol, forceV3000=kind == "v3000")
        reloaded = Chem.MolFromMolBlock(text, removeHs=False)
        if reloaded is None or reloaded.GetNumAtoms() != mol.GetNumAtoms():
            return text, {"identity": False, "max_coordinate_error": None}
        # RDKit MOL writes the ordered atom table, which this spike reads back directly.
        before_conf = mol.GetConformer()
        after_conf = reloaded.GetConformer()
        pairs = (
            (
                (before_conf.GetAtomPosition(i).x, before_conf.GetAtomPosition(i).y),
                (after_conf.GetAtomPosition(i).x, after_conf.GetAtomPosition(i).y),
            )
            for i in range(mol.GetNumAtoms())
        )
    observed = Chem.MolToSmiles(reloaded)
    return text, {
        "identity": observed == expected,
        "canonical_smiles": expected,
        "reloaded_smiles": observed,
        "max_coordinate_error": max(math.dist(first, second) for first, second in pairs),
    }


def draw(mol: Chem.Mol, *, expanded: bool = False) -> str:
    drawer = rdMolDraw2D.MolDraw2DSVG(520, 320)
    if expanded:
        for atom in mol.GetAtoms():
            drawer.drawOptions().atomLabels[atom.GetIdx()] = atom.GetSymbol()
    drawer.DrawMolecule(mol)
    drawer.FinishDrawing()
    return str(drawer.GetDrawingText())


def run(output_dir: Path) -> dict[str, object]:
    """Execute the spike and emit only identity-safe chemical exports."""
    output_dir.mkdir(parents=True, exist_ok=True)
    manual = make_manual_molecule()
    assert Chem.MolToSmiles(manual) == "CCO"
    remapped = Chem.MolFromSmiles(cxsmiles(manual))
    assert [atom.GetProp("stable_id") for atom in remapped.GetAtoms()] == [
        "atom-2",
        "atom-1",
        "atom-0",
    ]
    assert positions_by_id(remapped) == positions_by_id(manual)

    with_h = Chem.AddHs(manual, addCoords=True)
    before = manual.GetConformer()
    after = with_h.GetConformer()
    assert all(
        math.dist(tuple(before.GetAtomPosition(i)), tuple(after.GetAtomPosition(i))) == 0
        for i in range(manual.GetNumAtoms())
    )
    assert with_h.GetNumAtoms() == 9 and with_h.GetNumBonds() == 8
    assert Chem.MolToSmiles(Chem.RemoveHs(with_h)) == "CCO"
    explicit_drawing = draw(with_h, expanded=True)
    assert all(f"class='bond-{i} " in explicit_drawing for i in range(8))
    (output_dir / "manual-expanded.svg").write_text(explicit_drawing, encoding="utf-8")

    aromatic = Chem.MolFromSmiles("c1ccccc1")
    rdDepictor.Compute2DCoords(aromatic)
    assert all(bond.GetIsAromatic() for bond in aromatic.GetBonds())
    (output_dir / "aromatic.svg").write_text(draw(aromatic), encoding="utf-8")
    assembled = assemble_fragment()
    (output_dir / "fragment.smi").write_text(Chem.MolToSmiles(assembled) + "\n", encoding="utf-8")

    tetra = Chem.MolFromSmiles("C[C@H](F)Cl")
    set_2d(tetra, ((-1.9, -0.1), (0, 0), (0.08, 0.7), (0.55, -0.27)))
    unspecified = Chem.MolFromSmiles("FC=CF")
    set_2d(unspecified, ((-1, 1), (0, 0), (1, 0), (2, -1)))
    distorted = Chem.MolFromSmiles("F/C=C/F")
    set_2d(distorted, ((-1, 1), (0, 0), (1, 0), (2, 1)))
    conventional = Chem.Mol(distorted)
    rdDepictor.Compute2DCoords(conventional)
    disconnected = Chem.MolFromSmiles("CO.CC")
    set_2d(disconnected, ((0, 0), (0, 1), (2, 2), (4, 2)))

    cases = {
        "manual": manual,
        "tetrahedral": tetra,
        "unspecified-alkene": unspecified,
        "distorted-specified-alkene": distorted,
        "conventional-specified-alkene": conventional,
        "disconnected": disconnected,
    }
    exports: dict[str, dict[str, dict[str, object]]] = {}
    for name, mol in cases.items():
        smiles = Chem.MolToSmiles(mol)
        assert Chem.MolToSmiles(Chem.MolFromSmiles(smiles)) == smiles
        (output_dir / f"{name}.smi").write_text(smiles + "\n", encoding="utf-8")
        exports[name] = {}
        for kind, extension, tolerance in (
            ("cxsmiles", "cxsmiles", 1e-5),
            ("v2000", "v2000.mol", 1e-4),
            ("v3000", "v3000.mol", 1e-5),
        ):
            text, comparison = compare_export(mol, kind)
            deviation = comparison["max_coordinate_error"]
            safe = bool(comparison["identity"]) and isinstance(deviation, float)
            safe = safe and deviation <= tolerance
            comparison["accepted"] = safe
            if safe:
                (output_dir / f"{name}.{extension}").write_text(text + "\n", encoding="utf-8")
            exports[name][kind] = comparison
    report: dict[str, object] = {
        "rdkit": rdBase.rdkitVersion,
        "manual_smiles": Chem.MolToSmiles(manual),
        "assembled_smiles": Chem.MolToSmiles(assembled),
        "expanded_hydrogens": with_h.GetNumAtoms() - manual.GetNumAtoms(),
        "exports": exports,
    }
    (output_dir / "chemistry.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/artifacts/m0/chemistry"))
    run(parser.parse_args().output)
