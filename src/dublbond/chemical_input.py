"""Convert local chemical files into the same stable candidate representation."""

import io
from itertools import islice
from pathlib import Path

from rdkit import Chem
from rdkit.Chem import rdDepictor

from .chemistry import MoleculePolicy
from .generation import EdgeTrace, Outline
from .geometry import GeometryEdge, GeometryGraph, GeometryNode
from .grafting import _ordered
from .models import Point2D
from .preprocessing import MAX_IMAGE_BYTES


def chemical_input(path: Path, *, policy: MoleculePolicy | None = None) -> tuple[Outline, ...]:
    """Read sanitized MOL, SDF, SMILES, or CXSMILES from a bounded local file."""
    with path.open("rb") as stream:
        data = stream.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Chemical input exceeds the 25 MiB limit.")
    suffix = path.suffix.lower()
    if suffix == ".mol":
        records = [Chem.MolFromMolBlock(data.decode("utf-8"), removeHs=False)]
    elif suffix == ".sdf":
        records = list(islice(Chem.ForwardSDMolSupplier(io.BytesIO(data), removeHs=False), 10001))
        if len(records) > 10000:
            raise ValueError("SDF input exceeds the molecule count limit.")
    elif suffix in {".smi", ".smiles", ".cxsmiles", ".cxsm"}:
        parameters = Chem.SmilesParserParams()
        parameters.removeHs = False
        lines = [
            line.strip()
            for line in data.decode("utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        if len(lines) > 10000:
            raise ValueError("SMILES input exceeds the molecule count limit.")
        records = [Chem.MolFromSmiles(line, parameters) for line in lines]
    else:
        raise ValueError("Expected a local MOL, SDF, SMILES, or CXSMILES file.")
    if not records or any(molecule is None for molecule in records):
        raise ValueError("The file contains an invalid or unreadable molecular record.")
    policy = policy if policy is not None else MoleculePolicy(net_charge=None, allow_radicals=True)
    return tuple(_candidate(molecule, policy) for molecule in records)


def _candidate(molecule: Chem.Mol, policy: MoleculePolicy) -> Outline:
    if molecule.GetNumAtoms() > 512:
        raise ValueError("Imported molecule exceeds 512 atoms.")
    if not molecule.GetNumConformers():
        rdDepictor.Compute2DCoords(molecule)
    conformer = molecule.GetConformer()
    locations: dict[str, Point2D] = {}
    for index, atom in enumerate(molecule.GetAtoms()):
        atom.SetAtomMapNum(0)
        identifier = f"a{index}"
        atom.SetProp("dublbond_id", identifier)
        position = conformer.GetAtomPosition(index)
        locations[identifier] = float(position.x), float(position.y)
    for index, bond in enumerate(molecule.GetBonds()):
        bond.SetProp("dublbond_id", f"b{index}")
    result = _ordered(molecule, locations, policy, "import")
    nodes = tuple(GeometryNode(id=item.id, point=locations[item.id]) for item in result.graph.atoms)
    edges = tuple(
        GeometryEdge(
            id=bond.id,
            start=bond.start,
            end=bond.end,
            points=(locations[bond.start], locations[bond.end]),
            source_refs=("chemical-import",),
        )
        for bond in result.graph.bonds
        if locations[bond.start] != locations[bond.end]
    )
    return Outline(
        GeometryGraph(nodes=nodes, edges=edges),
        result,
        {node.id: (node.id,) for node in nodes},
        {edge.id: EdgeTrace((edge.start, edge.end), (edge.id,)) for edge in edges},
        (),
        0,
    )
