"""Build RDKit molecules from ordered graphs and enforce hard chemistry rules."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from pydantic import PositiveInt
from rdkit import Chem
from rdkit.Chem import rdCIPLabeler, rdMolDescriptors

from .models import (
    BondOrder,
    BondSpec,
    Connectivity,
    Diagnostic,
    Element,
    OrderedGraph,
    PotentialStereo,
    SchemaModel,
    ValidationReport,
)

BOND_TYPES = {
    "single": Chem.BondType.SINGLE,
    "double": Chem.BondType.DOUBLE,
    "triple": Chem.BondType.TRIPLE,
    "aromatic": Chem.BondType.AROMATIC,
}
BOND_ORDERS = {value: key for key, value in BOND_TYPES.items()}
ATOM_CHIRALITY = {
    "unspecified": Chem.ChiralType.CHI_UNSPECIFIED,
    "cw": Chem.ChiralType.CHI_TETRAHEDRAL_CW,
    "ccw": Chem.ChiralType.CHI_TETRAHEDRAL_CCW,
}
DOUBLE_STEREO = {"E": Chem.BondStereo.STEREOTRANS, "Z": Chem.BondStereo.STEREOCIS}


class MoleculePolicy(SchemaModel):
    """Hard element, bond, charge, radical, atom-budget, and connectivity rules."""

    allowed_elements: tuple[Element, ...] = (
        "C",
        "H",
        "N",
        "O",
        "S",
        "P",
        "B",
        "Si",
        "F",
        "Cl",
        "Br",
        "I",
    )
    allowed_bonds: tuple[BondOrder, ...] = ("single", "double", "triple", "aromatic")
    net_charge: int | None = 0
    allowed_atom_charges: tuple[int, ...] | None = None
    allow_radicals: bool = False
    max_heavy_atoms: PositiveInt = 250
    connectivity: Connectivity = "prefer_connected"


@dataclass(frozen=True, slots=True)
class BuiltMolecule:
    """Validated molecule with persistent graph identifiers and detached RDKit access."""

    graph: OrderedGraph
    report: ValidationReport
    atom_indices: Mapping[str, int]
    bond_indices: Mapping[str, int]
    _mol: Chem.Mol = field(compare=False, repr=False)

    def as_rdkit(self) -> Chem.Mol:
        """Return an editable RDKit copy without exposing the stored molecule."""
        return Chem.Mol(self._mol)


class MoleculeValidationError(ValueError):
    """Raised when a graph cannot become a validated molecule."""

    def __init__(self, report: ValidationReport) -> None:
        self.report = report
        super().__init__(" ".join(issue.message for issue in report.errors))


def _diagnostic(code: str, message: str, *ids: str) -> Diagnostic:
    return Diagnostic(code=code, message=message, affected_ids=ids)


def _reject(errors: list[Diagnostic]) -> None:
    if errors:
        raise MoleculeValidationError(ValidationReport(valid=False, errors=tuple(errors)))


def _check_structure(graph: OrderedGraph, policy: MoleculePolicy) -> None:
    errors = []
    if not graph.atoms:
        errors.append(_diagnostic("empty_graph", "At least one atom is required."))
    if len(graph.atoms) != len(graph.coordinates):
        errors.append(
            _diagnostic("coordinate_count", "Each atom requires one artistic coordinate.")
        )
    heavy = sum(atom.element != "H" for atom in graph.atoms)
    if heavy > policy.max_heavy_atoms:
        errors.append(
            _diagnostic("atom_budget", f"{heavy} heavy atoms exceeds the configured budget.")
        )
    neighbors: dict[str, set[str]] = {}
    for atom in graph.atoms:
        if atom.id in neighbors:
            errors.append(_diagnostic("duplicate_atom_id", "Atom IDs must be unique.", atom.id))
        neighbors[atom.id] = set()
        if atom.element not in policy.allowed_elements:
            errors.append(
                _diagnostic(
                    "element_policy", f"{atom.element} is outside the allowed palette.", atom.id
                )
            )

    seen_bonds = set()
    for bond in graph.bonds:
        if bond.id in seen_bonds:
            errors.append(_diagnostic("duplicate_bond_id", "Bond IDs must be unique.", bond.id))
        seen_bonds.add(bond.id)
        if bond.start not in neighbors or bond.end not in neighbors:
            errors.append(
                _diagnostic("missing_endpoint", "Both bond endpoints must exist.", bond.id)
            )
        elif bond.start == bond.end:
            errors.append(_diagnostic("self_bond", "An atom cannot bond to itself.", bond.id))
        elif bond.end in neighbors[bond.start]:
            errors.append(
                _diagnostic("duplicate_bond", "Only one bond may join an atom pair.", bond.id)
            )
        else:
            neighbors[bond.start].add(bond.end)
            neighbors[bond.end].add(bond.start)

    for bond in graph.bonds:
        refs = bond.stereo_references
        if bond.stereo == "unspecified":
            if refs is not None:
                errors.append(
                    _diagnostic(
                        "unexpected_stereo_references",
                        "References require specified stereo.",
                        bond.id,
                    )
                )
            continue
        if (
            bond.order != "double"
            or refs is None
            or refs[0] == bond.end
            or refs[1] == bond.start
            or refs[0] == refs[1]
            or refs[0] not in neighbors.get(bond.start, ())
            or refs[1] not in neighbors.get(bond.end, ())
        ):
            errors.append(
                _diagnostic(
                    "invalid_stereo_references",
                    "E/Z stereo requires one adjacent atom at each end.",
                    bond.id,
                )
            )
    _reject(errors)


def _to_rdkit(graph: OrderedGraph, atom_indices: dict[str, int]) -> Chem.Mol:
    editable = Chem.RWMol()
    for spec in graph.atoms:
        atom = Chem.Atom(spec.element)
        atom.SetProp("dublbond_id", spec.id)
        atom.SetIsotope(spec.isotope)
        atom.SetFormalCharge(spec.formal_charge)
        atom.SetNumExplicitHs(spec.explicit_hydrogens)
        atom.SetNoImplicit(spec.no_implicit)
        atom.SetNumRadicalElectrons(spec.radicals)
        atom.SetChiralTag(ATOM_CHIRALITY[spec.chirality])
        editable.AddAtom(atom)
    for bond_spec in graph.bonds:
        first, second = atom_indices[bond_spec.start], atom_indices[bond_spec.end]
        editable.AddBond(first, second, BOND_TYPES[bond_spec.order])
        bond = editable.GetBondBetweenAtoms(first, second)
        bond.SetProp("dublbond_id", bond_spec.id)
        if bond_spec.order == "aromatic":
            bond.SetIsAromatic(True)
            editable.GetAtomWithIdx(first).SetIsAromatic(True)
            editable.GetAtomWithIdx(second).SetIsAromatic(True)

    mol = editable.GetMol()
    Chem.SanitizeMol(mol)
    _assign_stereo(mol, graph, atom_indices)
    return mol


def _set_relative_stereo(
    bond: Chem.Bond, spec: BondSpec, atom_indices: dict[str, int], *, invert: bool = False
) -> None:
    assert spec.stereo_references is not None and spec.stereo != "unspecified"
    first, second = spec.stereo_references
    bond.SetStereoAtoms(atom_indices[first], atom_indices[second])
    direction = ("Z" if spec.stereo == "E" else "E") if invert else spec.stereo
    bond.SetStereo(DOUBLE_STEREO[direction])


def _assign_stereo(mol: Chem.Mol, graph: OrderedGraph, atom_indices: dict[str, int]) -> None:
    specified = {
        index: spec for index, spec in enumerate(graph.bonds) if spec.stereo != "unspecified"
    }
    for index, spec in specified.items():
        _set_relative_stereo(mol.GetBondWithIdx(index), spec, atom_indices)

    def label() -> None:
        for bond in mol.GetBonds():
            bond.SetBondDir(Chem.BondDir.NONE)
        Chem.SetDoubleBondNeighborDirections(mol)
        Chem.AssignStereochemistry(mol, cleanIt=True, force=True)
        if specified:
            for index in specified:
                mol.GetBondWithIdx(index).ClearProp("_CIPCode")
            rdCIPLabeler.AssignCIPLabels(mol, [], list(specified))

    label()
    corrected = False
    for index, spec in specified.items():
        bond = mol.GetBondWithIdx(index)
        if bond.HasProp("_CIPCode") and bond.GetProp("_CIPCode") != spec.stereo:
            _set_relative_stereo(bond, spec, atom_indices, invert=True)
            corrected = True
    if corrected:
        label()


def _validate_rdkit(mol: Chem.Mol, graph: OrderedGraph, policy: MoleculePolicy) -> ValidationReport:
    errors = []
    for index, spec in enumerate(graph.atoms):
        atom = mol.GetAtomWithIdx(index)
        observed = (
            atom.GetIsotope(),
            atom.GetFormalCharge(),
            atom.GetNumExplicitHs(),
            atom.GetNumRadicalElectrons(),
        )
        requested = (spec.isotope, spec.formal_charge, spec.explicit_hydrogens, spec.radicals)
        if observed != requested:
            errors.append(
                _diagnostic(
                    "changed_atom_state",
                    "RDKit changed a declared isotope, charge, hydrogen count, or radical state.",
                    spec.id,
                )
            )
        if atom.GetChiralTag() != ATOM_CHIRALITY[spec.chirality]:
            errors.append(
                _diagnostic(
                    "changed_atom_stereo", "RDKit could not preserve declared atom stereo.", spec.id
                )
            )
        if (
            policy.allowed_atom_charges is not None
            and atom.GetFormalCharge() not in policy.allowed_atom_charges
        ):
            errors.append(
                _diagnostic(
                    "atom_charge_policy", "Formal charge is outside the allowed palette.", spec.id
                )
            )
        if not policy.allow_radicals and atom.GetNumRadicalElectrons():
            errors.append(_diagnostic("radical_policy", "Radical electrons are disabled.", spec.id))

    for index, bond_spec in enumerate(graph.bonds):
        bond = mol.GetBondWithIdx(index)
        if BOND_ORDERS.get(bond.GetBondType()) not in policy.allowed_bonds:
            errors.append(
                _diagnostic(
                    "bond_policy", "Sanitized bond is outside the allowed palette.", bond_spec.id
                )
            )
        if bond_spec.stereo != "unspecified" and (
            not bond.HasProp("_CIPCode") or bond.GetProp("_CIPCode") != bond_spec.stereo
        ):
            errors.append(
                _diagnostic(
                    "changed_bond_stereo",
                    "RDKit could not preserve declared bond stereo.",
                    bond_spec.id,
                )
            )
        if bond_spec.stereo == "unspecified" and bond.GetStereo() not in {
            Chem.BondStereo.STEREONONE,
            Chem.BondStereo.STEREOANY,
        }:
            errors.append(
                _diagnostic(
                    "inferred_bond_stereo", "Bond stereo must remain unspecified.", bond_spec.id
                )
            )

    components = Chem.GetMolFrags(mol)
    charge = int(Chem.GetFormalCharge(mol))
    if policy.connectivity == "strict_connected" and len(components) != 1:
        errors.append(
            _diagnostic("connectivity_policy", "The molecule must have one connected component.")
        )
    if policy.net_charge is not None and charge != policy.net_charge:
        errors.append(_diagnostic("net_charge_policy", f"Net charge must be {policy.net_charge}."))
    _reject(errors)

    canonical = str(Chem.MolToSmiles(mol, isomericSmiles=True))
    parser = Chem.SmilesParserParams()
    parser.removeHs = False
    round_trip = Chem.MolFromSmiles(canonical, parser)
    if round_trip is None or Chem.MolToSmiles(round_trip, isomericSmiles=True) != canonical:
        _reject([_diagnostic("identity_round_trip", "Isomeric SMILES did not preserve identity.")])

    warnings: tuple[Diagnostic, ...] = ()
    if (
        charge == 0
        and len(components) > 1
        and any(
            sum(mol.GetAtomWithIdx(index).GetFormalCharge() for index in component)
            for component in components
        )
    ):
        warnings = (
            _diagnostic(
                "separate_charged_components", "The neutral graph contains charged components."
            ),
        )

    stereo = []
    for info in Chem.FindPotentialStereo(mol):
        kind: Literal["atom", "bond"]
        if info.type == Chem.StereoType.Atom_Tetrahedral:
            kind, stable_id = "atom", graph.atoms[info.centeredOn].id
        elif info.type == Chem.StereoType.Bond_Double:
            kind, stable_id = "bond", graph.bonds[info.centeredOn].id
        else:
            continue
        stereo.append(
            PotentialStereo(
                id=stable_id, kind=kind, specified=info.specified == Chem.StereoSpecified.Specified
            )
        )

    hydrogens = sum(atom.GetTotalNumHs() + (atom.GetAtomicNum() == 1) for atom in mol.GetAtoms())
    return ValidationReport(
        valid=True,
        warnings=warnings,
        canonical_smiles=canonical,
        formula=str(rdMolDescriptors.CalcMolFormula(mol)),
        heavy_atoms=int(mol.GetNumHeavyAtoms()),
        hydrogens=hydrogens,
        components=len(components),
        net_charge=charge,
        radicals=sum(atom.GetNumRadicalElectrons() for atom in mol.GetAtoms()),
        stereo=tuple(stereo),
    )


def build_molecule(graph: OrderedGraph, policy: MoleculePolicy | None = None) -> BuiltMolecule:
    """Build and sanitize a molecule, then attach the ordered artistic coordinates.

    Raises
    ------
    MoleculeValidationError
        If the graph or its sanitized molecule violates hard validity rules.
    """
    policy = policy if policy is not None else MoleculePolicy()
    _check_structure(graph, policy)
    atom_indices = {spec.id: index for index, spec in enumerate(graph.atoms)}
    bond_indices = {spec.id: index for index, spec in enumerate(graph.bonds)}
    try:
        mol = _to_rdkit(graph, atom_indices)
    except (ValueError, RuntimeError, OverflowError) as exc:
        report = ValidationReport(
            valid=False,
            errors=(_diagnostic("rdkit_sanitization", f"RDKit rejected the ordered graph: {exc}"),),
        )
        raise MoleculeValidationError(report) from exc
    report = _validate_rdkit(mol, graph, policy)
    conformer = Chem.Conformer(len(graph.atoms))
    conformer.Set3D(False)
    for index, (x, y) in enumerate(graph.coordinates):
        conformer.SetAtomPosition(index, (x, y, 0.0))
    mol.AddConformer(conformer, assignId=True)
    return BuiltMolecule(
        graph, report, MappingProxyType(atom_indices), MappingProxyType(bond_indices), mol
    )


def validate_molecule(
    graph: OrderedGraph, policy: MoleculePolicy | None = None
) -> ValidationReport:
    """Return a validation report after applying the same checks as the builder."""
    try:
        return build_molecule(graph, policy).report
    except MoleculeValidationError as exc:
        return exc.report
