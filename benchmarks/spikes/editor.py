"""Verify a browser-exported Ketcher port snapshot independently with RDKit."""

import argparse
import json
from pathlib import Path

from rdkit import Chem


def verify_port(molfile: Path, atom_map: int) -> dict[str, object]:
    """Find the mapped oxygen after atom reordering and test capping and attachment."""
    mol = Chem.MolFromMolFile(str(molfile), removeHs=False)
    if mol is None:
        raise ValueError("RDKit could not read the editor's MOL file")
    mapped = [atom for atom in mol.GetAtoms() if atom.GetAtomMapNum() == atom_map]
    if len(mapped) != 1 or mapped[0].GetSymbol() != "O":
        raise ValueError("The editor port does not map to one oxygen atom")
    original_index = mapped[0].GetIdx()
    reordered = Chem.RenumberAtoms(mol, list(reversed(range(mol.GetNumAtoms()))))
    (selected,) = (atom for atom in reordered.GetAtoms() if atom.GetAtomMapNum() == atom_map)
    remapped_index = selected.GetIdx()
    assert original_index != remapped_index
    for atom in reordered.GetAtoms():
        atom.SetAtomMapNum(0)
    assert Chem.MolToSmiles(reordered) == "CCO"

    template = Chem.RWMol(reordered)
    dummy = Chem.Atom(0)
    dummy.SetAtomMapNum(1)
    dummy_index = template.AddAtom(dummy)
    template.AddBond(remapped_index, dummy_index, Chem.BondType.SINGLE)
    Chem.SanitizeMol(template)
    assert Chem.MolToSmiles(template) == "CCO[*:1]"

    capped = Chem.RWMol(template)
    capped.RemoveAtom(dummy_index)
    Chem.SanitizeMol(capped)
    assert Chem.MolToSmiles(capped) == "CCO"

    attached = Chem.molzip(template, Chem.MolFromSmiles("[*:1]C"))
    Chem.SanitizeMol(attached)
    assert Chem.MolToSmiles(attached) == "CCOC"
    return {
        "atom_map": atom_map,
        "mapped_element": "O",
        "original_index": original_index,
        "reordered_index": remapped_index,
        "template": Chem.MolToSmiles(template),
        "capped": Chem.MolToSmiles(capped),
        "assembled": Chem.MolToSmiles(attached),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("molfile", type=Path)
    parser.add_argument("--map", required=True, type=int, dest="atom_map")
    args = parser.parse_args()
    print(json.dumps(verify_port(args.molfile, args.atom_map)))
