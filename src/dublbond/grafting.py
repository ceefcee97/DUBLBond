"""Fit and graft two-port fragments into copies of the direct candidate."""

from dataclasses import replace
from itertools import permutations
from math import dist
from types import MappingProxyType
from typing import Literal, cast

import networkx as nx
from rdkit import Chem
from rdkit.Chem import rdCIPLabeler

from .chemistry import ATOM_CHIRALITY, BOND_ORDERS, BuiltMolecule, MoleculePolicy, build_molecule
from .fragments import CompiledFragment, FragmentError
from .generation import EdgeTrace, Outline, TopologyChange
from .models import AtomSpec, BondOrder, BondSpec, Element, OrderedGraph, Point2D

CHIRALITY_NAMES = {value: key for key, value in ATOM_CHIRALITY.items()}


def _ordered(
    mol: Chem.Mol, points: dict[str, Point2D], policy: MoleculePolicy, prefix: str
) -> BuiltMolecule:
    Chem.AssignStereochemistry(mol, cleanIt=True, force=True)
    rdCIPLabeler.AssignCIPLabels(mol)
    atoms = []
    for atom in mol.GetAtoms():
        if atom.HasQuery() or atom.GetAtomicNum() == 0 or not atom.HasProp("dublbond_id"):
            raise FragmentError("The graft did not resolve every atom and attachment.")
        tag = CHIRALITY_NAMES.get(atom.GetChiralTag())
        if tag is None:
            raise FragmentError("Unsupported atom stereo in graft.")
        atoms.append(
            AtomSpec(
                id=atom.GetProp("dublbond_id"),
                element=cast(Element, atom.GetSymbol()),
                isotope=atom.GetIsotope(),
                formal_charge=atom.GetFormalCharge(),
                explicit_hydrogens=atom.GetNumExplicitHs(),
                no_implicit=atom.GetNoImplicit(),
                radicals=atom.GetNumRadicalElectrons(),
                chirality=cast(Literal["unspecified", "cw", "ccw"], tag),
            )
        )
    bonds = []
    for index, bond in enumerate(mol.GetBonds()):
        if bond.HasQuery() or bond.GetBondType() not in BOND_ORDERS:
            raise FragmentError("Unsupported bond in graft.")
        stereo = bond.GetProp("_CIPCode") if bond.HasProp("_CIPCode") else "unspecified"
        if stereo not in {"E", "Z", "unspecified"}:
            raise FragmentError("Unsupported bond stereo in graft.")
        refs = (
            tuple(atoms[index].id for index in bond.GetStereoAtoms())
            if stereo != "unspecified"
            else None
        )
        bonds.append(
            BondSpec(
                id=bond.GetProp("dublbond_id")
                if bond.HasProp("dublbond_id")
                else f"{prefix}:b{index}",
                start=atoms[bond.GetBeginAtomIdx()].id,
                end=atoms[bond.GetEndAtomIdx()].id,
                order=cast(BondOrder, BOND_ORDERS[bond.GetBondType()]),
                stereo=cast(Literal["unspecified", "E", "Z"], stereo),
                stereo_references=refs,
            )
        )
    return build_molecule(
        OrderedGraph(
            atoms=tuple(atoms),
            bonds=tuple(bonds),
            coordinates=tuple(points[atom.id] for atom in atoms),
        ),
        policy,
    )


def _fit(
    reference: tuple[Point2D, ...], ports: tuple[int, int], endpoints: tuple[Point2D, Point2D]
) -> tuple[Point2D, ...]:
    first, second = (complex(*reference[index]) for index in ports)
    a, b = (complex(*point) for point in endpoints)
    if first == second or a == b:
        raise FragmentError("Coincident attachment ports cannot define a layout.")
    transform = (b - a) / (second - first)
    return tuple(
        (point.real, point.imag)
        for value in reference
        for point in (a + (complex(*value) - first) * transform,)
    )


def _trace(
    parent: Outline,
    built: BuiltMolecule,
    edge_id: str,
    old_bond: str,
    endpoints: tuple[str, str],
    new_atoms: set[str],
) -> tuple[dict[str, EdgeTrace], tuple[str, ...]]:
    graph = nx.Graph()
    records = {bond.id: bond for bond in built.graph.bonds}
    new_bonds = set(records) - parent.molecule.bond_indices.keys()
    for identifier in sorted(new_bonds):
        bond = records[identifier]
        if {bond.start, bond.end} <= new_atoms.union(endpoints):
            graph.add_edge(bond.start, bond.end, id=identifier)
    start, end = endpoints
    if start not in graph or end not in graph or not nx.has_path(graph, start, end):
        raise FragmentError("The fitted template did not connect the source path.")
    pathway = tuple(nx.shortest_path(graph, start, end))
    bonds = tuple(graph[a][b]["id"] for a, b in zip(pathway, pathway[1:], strict=False))
    trace = parent.edge_traces[edge_id]
    index = trace.bond_ids.index(old_bond)
    traces = dict(parent.edge_traces)
    traces[edge_id] = EdgeTrace(
        (*trace.atom_ids[:index], *pathway, *trace.atom_ids[index + 2 :]),
        (*trace.bond_ids[:index], *bonds, *trace.bond_ids[index + 1 :]),
    )
    return traces, tuple(sorted(new_bonds))


def graft(
    parent: Outline,
    fragment: CompiledFragment,
    edge_id: str,
    bond_index: int,
    policy: MoleculePolicy,
    *,
    reverse: bool = False,
) -> Outline:
    """Replace one traced bond with a fitted, validated fragment on a copy."""
    trace = parent.edge_traces[edge_id]
    old_bond = trace.bond_ids[bond_index]
    start, end = trace.atom_ids[bond_index : bond_index + 2]
    endpoints = start, end
    if len(fragment.template.ports) != 2 or any(
        "single" not in port.bond_orders for port in fragment.template.ports
    ):
        raise FragmentError("Direct grafting needs two single-bond-compatible ports.")
    if parent.molecule.graph.bonds[parent.molecule.bond_indices[old_bond]].order != "single":
        raise FragmentError("Only a single source bond can be replaced by this graft.")
    prefix = f"{old_bond}:f"
    parent_points = dict(
        zip(
            (atom.id for atom in parent.molecule.graph.atoms),
            parent.molecule.graph.coordinates,
            strict=True,
        )
    )
    children = fragment.as_rdkit()
    ports = tuple(reversed(fragment.template.ports)) if reverse else fragment.template.ports
    first, second = (fragment.dummy_indices[port.id] for port in ports)
    placement = _fit(
        fragment.coordinates, (first, second), (parent_points[start], parent_points[end])
    )
    if dist(parent_points[start], parent_points[end]) < 1e-9:
        raise FragmentError("The source bond is too short for stable fragment alignment.")
    new_atoms = set()
    for atom, point in zip(children.GetAtoms(), placement, strict=True):
        if atom.GetAtomicNum():
            identifier = f"{prefix}:a{atom.GetIdx()}"
            atom.SetProp("dublbond_id", identifier)
            parent_points[identifier] = point
            new_atoms.add(identifier)
    children.GetAtomWithIdx(first).SetAtomMapNum(1)
    children.GetAtomWithIdx(second).SetAtomMapNum(2)
    scaffold = Chem.RWMol(parent.molecule.as_rdkit())
    scaffold.RemoveConformer(scaffold.GetConformer().GetId())
    children.RemoveAllConformers()
    first_parent, second_parent = (parent.molecule.atom_indices[atom] for atom in endpoints)
    scaffold.RemoveBond(first_parent, second_parent)
    for index, neighbor in enumerate((first_parent, second_parent), start=1):
        dummy = Chem.Atom(0)
        dummy.SetAtomMapNum(index)
        graft_point = scaffold.AddAtom(dummy)
        scaffold.AddBond(neighbor, graft_point, Chem.BondType.SINGLE)
    try:
        combo = Chem.CombineMols(scaffold, children)
        molecule = Chem.molzip(combo)
        Chem.SanitizeMol(molecule)
    except (ValueError, RuntimeError) as exc:
        raise FragmentError("RDKit rejected the fitted fragment attachment.") from exc
    built = _ordered(molecule, parent_points, policy, prefix)
    traces, changes = _trace(parent, built, edge_id, old_bond, endpoints, new_atoms)
    source_edge = next(edge for edge in parent.source.edges if edge.id == edge_id)
    return replace(
        parent,
        molecule=built,
        edge_traces=MappingProxyType(traces),
        changes=(
            *parent.changes,
            TopologyChange("fragment_graft", (source_edge.start, source_edge.end), changes),
        ),
        fragment_ids=(*parent.fragment_ids, fragment.template.id),
    )


def graft_junction(
    parent: Outline, fragment: CompiledFragment, node_id: str, policy: MoleculePolicy
) -> Outline:
    """Replace a single junction atom with a fitted fragment of matching degree."""
    (center,) = parent.node_atoms[node_id]
    incidences: list[tuple[str, bool, str]] = []
    for edge in parent.source.edges:
        if edge.start == edge.end:
            continue
        trace = parent.edge_traces[edge.id]
        if edge.start == node_id:
            incidences.append((edge.id, True, trace.atom_ids[1]))
        elif edge.end == node_id:
            incidences.append((edge.id, False, trace.atom_ids[-2]))
    if len(incidences) != len(fragment.template.ports) or not 3 <= len(incidences) <= 6:
        raise FragmentError("Junction and scaffold port counts do not match.")
    if len({item[2] for item in incidences}) != len(incidences):
        raise FragmentError("The junction exits do not have distinct attachment atoms.")
    if any("single" not in port.bond_orders for port in fragment.template.ports):
        raise FragmentError("Junction fitting requires single-bond-compatible ports.")

    prefix = f"{node_id}:junction"
    points = dict(
        zip(
            (atom.id for atom in parent.molecule.graph.atoms),
            parent.molecule.graph.coordinates,
            strict=True,
        )
    )
    template = fragment.as_rdkit()
    template.RemoveAllConformers()
    coordinates = tuple(complex(*point) for point in fragment.coordinates)
    targets = tuple(complex(*points[item[2]]) for item in incidences)
    target_center = sum(targets) / len(targets)
    centered_targets = tuple(target - target_center for target in targets)
    port_atoms = tuple(fragment.dummy_indices[port.id] for port in fragment.template.ports)
    port_center = sum(coordinates[i] for i in port_atoms) / len(port_atoms)
    trials = []
    for order in permutations(port_atoms):
        vectors = tuple(coordinates[index] - port_center for index in order)
        energy = sum(abs(vector) ** 2 for vector in vectors)
        if energy <= 1e-12:
            continue
        transform = (
            sum(a * b.conjugate() for a, b in zip(centered_targets, vectors, strict=True)) / energy
        )
        error = sum(
            abs(a - b * transform) ** 2 for a, b in zip(centered_targets, vectors, strict=True)
        )
        if abs(transform) > 1e-6:
            trials.append((error, order, transform))
    if not trials:
        raise FragmentError("Could not align the junction ports.")
    _, ordering, transform = min(trials, key=lambda fit: (fit[0], fit[1]))

    atoms = []
    for atom, coordinate in zip(template.GetAtoms(), coordinates, strict=True):
        if atom.GetAtomicNum():
            identifier = f"{prefix}:a{atom.GetIdx()}"
            position = target_center + (coordinate - port_center) * transform
            points[identifier] = (position.real, position.imag)
            atom.SetProp("dublbond_id", identifier)
            atoms.append(identifier)
    linked = []
    for label, index in enumerate(ordering, start=1):
        dummy = template.GetAtomWithIdx(index)
        dummy.SetAtomMapNum(label)
        (neighbor,) = dummy.GetNeighbors()
        linked.append(neighbor.GetProp("dublbond_id"))

    scaffold = Chem.RWMol(parent.molecule.as_rdkit())
    scaffold.RemoveAllConformers()
    center_index = parent.molecule.atom_indices[center]
    if scaffold.GetAtomWithIdx(center_index).GetDegree() != len(incidences):
        raise FragmentError("The source junction has untracked bonds.")
    scaffold.RemoveAtom(center_index)
    for label, (_, _, neighbor) in enumerate(incidences, start=1):
        anchor = parent.molecule.atom_indices[neighbor]
        anchor -= anchor > center_index
        dummy = Chem.Atom(0)
        dummy.SetAtomMapNum(label)
        scaffold.AddBond(anchor, scaffold.AddAtom(dummy), Chem.BondType.SINGLE)
    try:
        molecule = Chem.molzip(Chem.CombineMols(scaffold, template))
        Chem.SanitizeMol(molecule)
    except (ValueError, RuntimeError) as exc:
        raise FragmentError("RDKit rejected the fitted junction attachment.") from exc
    built = _ordered(molecule, points, policy, prefix)
    by_pair = {frozenset((bond.start, bond.end)): bond.id for bond in built.graph.bonds}
    traces = dict(parent.edge_traces)
    for (edge_id, start, neighbor), linked_atom in zip(incidences, linked, strict=True):
        old = traces[edge_id]
        bonded = by_pair[frozenset((neighbor, linked_atom))]
        traces[edge_id] = (
            EdgeTrace((linked_atom, *old.atom_ids[1:]), (bonded, *old.bond_ids[1:]))
            if start
            else EdgeTrace((*old.atom_ids[:-1], linked_atom), (*old.bond_ids[:-1], bonded))
        )
    memberships = {**parent.node_atoms, node_id: tuple(atoms)}
    changed_bonds = tuple(sorted(built.bond_indices.keys() - parent.molecule.bond_indices.keys()))
    return replace(
        parent,
        molecule=built,
        node_atoms=MappingProxyType(memberships),
        edge_traces=MappingProxyType(traces),
        changes=(*parent.changes, TopologyChange("junction_scaffold", (node_id,), changed_bonds)),
        fragment_ids=(*parent.fragment_ids, fragment.template.id),
    )
