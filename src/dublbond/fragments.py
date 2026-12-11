"""Validated fragment templates, optional caps, and mapped RDKit assembly."""

from dataclasses import dataclass
from math import hypot
from types import MappingProxyType
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator
from rdkit import Chem
from rdkit.Chem import rdDepictor

from .models import Point2D, SchemaModel, SchemaVersion, StableId

type PortBond = Literal["single", "double", "triple"]
type FragmentRole = Literal["linker", "junction", "ring", "terminal"]
PORT_BONDS = {
    "single": Chem.BondType.SINGLE,
    "double": Chem.BondType.DOUBLE,
    "triple": Chem.BondType.TRIPLE,
}
BOND_NAMES = {order: name for name, order in PORT_BONDS.items()}
SUPPORTED_ELEMENTS = {"C", "H", "N", "O", "S", "P", "B", "Si", "F", "Cl", "Br", "I"}


class Port(SchemaModel):
    """Attachment declared on one mapped degree-one dummy atom."""

    id: StableId
    map_number: Annotated[int, Field(gt=0)]
    direction: Point2D
    bond_orders: Annotated[tuple[PortBond, ...], Field(min_length=1)] = ("single",)
    required: bool = True
    cap: Literal["implicit_hydrogen", "forbidden"] = "forbidden"
    compatibility: tuple[StableId, ...] = ()

    @model_validator(mode="after")
    def check_policy(self) -> Self:
        if abs(hypot(*self.direction) - 1.0) > 1e-6:
            raise ValueError("A port requires a unit outward direction.")
        if len(set(self.bond_orders)) != len(self.bond_orders):
            raise ValueError("Port bond orders must be unique.")
        if not self.required and self.cap == "forbidden":
            raise ValueError("An optional port requires an explicit cap rule.")
        return self


class FragmentTemplate(SchemaModel):
    """Versioned molecular fragment and its declared local attachment ports."""

    schema_version: SchemaVersion = 1
    id: StableId
    name: Annotated[str, Field(min_length=1, max_length=128)]
    mapped_smiles: Annotated[str, Field(min_length=1, max_length=8192)]
    ports: Annotated[tuple[Port, ...], Field(max_length=32)]
    roles: Annotated[tuple[FragmentRole, ...], Field(min_length=1)]
    coordinates: tuple[Point2D, ...] | None = None
    preferences: tuple[StableId, ...] = ()
    weight: Annotated[float, Field(gt=0)] = 1.0


class FragmentError(ValueError):
    """The template or the requested port operation cannot be represented safely."""


@dataclass(frozen=True, slots=True)
class CompiledFragment:
    """Checked template, reference layout, and port-to-atom index mapping."""

    template: FragmentTemplate
    dummy_indices: MappingProxyType[str, int]
    neighbor_indices: MappingProxyType[str, int]
    coordinates: tuple[Point2D, ...]
    _molecule: Chem.Mol

    def as_rdkit(self) -> Chem.Mol:
        """Return a detached copy of the parsed fragment."""
        return Chem.Mol(self._molecule)


@dataclass(frozen=True, slots=True)
class PortAddress:
    """One port in an ordered list of fragment instances."""

    instance: int
    port: str


@dataclass(frozen=True, slots=True)
class Attachment:
    """A bond to create between two compatible instances or positions."""

    first: PortAddress
    second: PortAddress
    order: PortBond = "single"


def _unique_port_maps(template: FragmentTemplate) -> dict[int, Port]:
    by_map = {port.map_number: port for port in template.ports}
    if len(by_map) != len(template.ports) or len({port.id for port in template.ports}) != len(
        template.ports
    ):
        raise FragmentError("Port IDs and map numbers must be unique.")
    return by_map


def compile_fragment(template: FragmentTemplate) -> CompiledFragment:
    """Parse, sanitize, and validate the allowed local operations of a fragment."""
    definitions = _unique_port_maps(template)
    parameters = Chem.SmilesParserParams()
    parameters.parseName = False
    parameters.allowCXSMILES = False
    parameters.removeHs = False
    mol = Chem.MolFromSmiles(template.mapped_smiles, parameters)
    if mol is None or not mol.GetNumAtoms() or len(Chem.GetMolFrags(mol)) != 1:
        raise FragmentError("A fragment must parse as one connected molecule.")
    if mol.GetNumAtoms() > 512:
        raise FragmentError("Fragment exceeds the atom limit.")
    if any(
        bond.HasQuery() or bond.GetBondType() not in (*PORT_BONDS.values(), Chem.BondType.AROMATIC)
        for bond in mol.GetBonds()
    ):
        raise FragmentError("Unsupported or query bond in fragment.")
    dummy_indices: dict[str, int] = {}
    neighbor_indices: dict[str, int] = {}
    for atom in mol.GetAtoms():
        if atom.HasQuery():
            raise FragmentError("Query atoms are unsupported in fragments.")
        if atom.GetAtomicNum() != 0:
            if atom.GetSymbol() not in SUPPORTED_ELEMENTS:
                raise FragmentError(f"Fragment uses unsupported element {atom.GetSymbol()}.")
            atom.SetAtomMapNum(0)
            continue
        map_number = atom.GetAtomMapNum()
        port = definitions.get(map_number)
        if port is None or port.id in dummy_indices or atom.GetDegree() != 1:
            raise FragmentError("Each dummy must have one neighbor and a distinct declared map.")
        (neighbor,) = atom.GetNeighbors()
        if neighbor.GetAtomicNum() <= 1:
            raise FragmentError("A port must attach to a non-hydrogen real atom.")
        order = BOND_NAMES.get(atom.GetBonds()[0].GetBondType())
        if order not in port.bond_orders:
            raise FragmentError(f"Port {port.id} excludes the bond order supplied by its template.")
        dummy_indices[port.id], neighbor_indices[port.id] = atom.GetIdx(), neighbor.GetIdx()
    if set(dummy_indices) != {port.id for port in template.ports}:
        raise FragmentError("A declared port has no mapped dummy atom.")
    if template.coordinates is None:
        rdDepictor.Compute2DCoords(mol)
        conformer = mol.GetConformer()
        coordinates = tuple(
            (float(position.x), float(position.y))
            for index in range(mol.GetNumAtoms())
            for position in (conformer.GetAtomPosition(index),)
        )
    else:
        coordinates = template.coordinates
        if len(coordinates) != mol.GetNumAtoms():
            raise FragmentError("Fragment coordinates must match the ordered atom table.")
    compiled = CompiledFragment(
        template,
        MappingProxyType(dummy_indices),
        MappingProxyType(neighbor_indices),
        coordinates,
        mol,
    )
    for port in template.ports:
        native = mol.GetAtomWithIdx(dummy_indices[port.id]).GetBonds()[0].GetBondType()
        for order in port.bond_orders:
            if PORT_BONDS[order] == native:
                continue
            variant = Chem.RWMol(mol)
            variant.GetAtomWithIdx(dummy_indices[port.id]).GetBonds()[0].SetBondType(
                PORT_BONDS[order]
            )
            try:
                Chem.SanitizeMol(variant)
            except (ValueError, RuntimeError) as exc:
                raise FragmentError(
                    f"Port {port.id} cannot realize its declared {order} bond."
                ) from exc
        if not port.required:
            capped = Chem.RWMol(mol)
            _cap(capped, dummy_indices[port.id], port)
    return compiled


def _specified_atoms(mol: Chem.Mol) -> set[str]:
    return {
        atom.GetProp("dublbond_id")
        for atom in mol.GetAtoms()
        if atom.HasProp("dublbond_id") and atom.GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED
    }


def _cap(mol: Chem.RWMol, index: int, port: Port) -> None:
    if port.required or port.cap != "implicit_hydrogen":
        raise FragmentError(f"Required port {port.id} was not attached.")
    dummy = mol.GetAtomWithIdx(index)
    (neighbor,) = dummy.GetNeighbors()
    starting_h = neighbor.GetTotalNumHs()
    ordering = int(dummy.GetBonds()[0].GetBondTypeAsDouble())
    neighbor_index = neighbor.GetIdx()
    was_stereo = neighbor.GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED
    mol.RemoveAtom(index)
    target = mol.GetAtomWithIdx(neighbor_index - (neighbor_index > index))
    try:
        Chem.SanitizeMol(mol)
        Chem.AssignStereochemistry(mol, cleanIt=True, force=True)
    except (ValueError, RuntimeError) as exc:
        raise FragmentError(f"The hydrogen cap for {port.id} failed RDKit validation.") from exc
    if target.GetTotalNumHs() != starting_h + ordering:
        raise FragmentError(f"The hydrogen cap for {port.id} did not restore the declared valence.")
    if was_stereo and target.GetChiralTag() == Chem.ChiralType.CHI_UNSPECIFIED:
        raise FragmentError(f"The cap for {port.id} would lose specified atom stereo.")


def assemble_fragments(
    fragments: tuple[CompiledFragment, ...], attachments: tuple[Attachment, ...]
) -> Chem.Mol:
    """Attach compatible ports and sanitize the complete molecule with no remaining dummies."""
    if not fragments:
        raise FragmentError("An assembly requires at least one fragment.")
    assigned: dict[PortAddress, tuple[int, PortBond]] = {}
    ports = {
        PortAddress(index, port.id): port
        for index, fragment in enumerate(fragments)
        for port in fragment.template.ports
    }
    for label, attachment in enumerate(attachments, 1):
        left, right = attachment.first, attachment.second
        if (
            left == right
            or left not in ports
            or right not in ports
            or left in assigned
            or right in assigned
        ):
            raise FragmentError("Every attachment requires two different unused declared ports.")
        a, b = ports[left], ports[right]
        if attachment.order not in a.bond_orders or attachment.order not in b.bond_orders:
            raise FragmentError("The attachment order is incompatible with a port.")
        if (
            a.compatibility
            and b.compatibility
            and not set(a.compatibility).intersection(b.compatibility)
        ):
            raise FragmentError("The port compatibility labels do not match.")
        assigned[left] = assigned[right] = (label, attachment.order)

    instances = []
    for index, fragment in enumerate(fragments):
        mol = Chem.RWMol(fragment.as_rdkit())
        for atom in mol.GetAtoms():
            if atom.GetAtomicNum():
                atom.SetProp("dublbond_id", f"fragment-{index}:a{atom.GetIdx()}")
        cap_indices = []
        for port in fragment.template.ports:
            address = PortAddress(index, port.id)
            dummy = fragment.dummy_indices[port.id]
            if address not in assigned:
                cap_indices.append((dummy, port))
                continue
            label, order = assigned[address]
            atom = mol.GetAtomWithIdx(dummy)
            atom.SetAtomMapNum(label)
            atom.GetBonds()[0].SetBondType(PORT_BONDS[order])
        for dummy, port in sorted(cap_indices, key=lambda item: item[0], reverse=True):
            _cap(mol, dummy, port)
        instances.append(mol.GetMol())

    combined = instances[0]
    for mol in instances[1:]:
        combined = Chem.CombineMols(combined, mol)
    expected_stereo = _specified_atoms(combined)
    try:
        result = Chem.molzip(combined) if attachments else combined
        Chem.SanitizeMol(result)
        Chem.AssignStereochemistry(result, cleanIt=True, force=True)
    except (ValueError, RuntimeError) as exc:
        raise FragmentError("The fragment assembly failed RDKit validation.") from exc
    if any(atom.GetAtomicNum() == 0 or atom.HasQuery() for atom in result.GetAtoms()):
        raise FragmentError("The assembly contains unresolved attachment atoms.")
    if len(Chem.GetMolFrags(result)) != 1:
        raise FragmentError("The assembly is disconnected.")
    if _specified_atoms(result) != expected_stereo:
        raise FragmentError("The attachment would change the presence of specified atom stereo.")
    return result
