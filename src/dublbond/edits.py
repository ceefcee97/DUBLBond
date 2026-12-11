"""Immutable, provenance-preserving local chemical edits."""

from dataclasses import replace
from types import MappingProxyType
from typing import Literal

from .chemistry import MoleculePolicy, build_molecule
from .config import derive_seed
from .generation import EdgeTrace, Outline
from .models import AtomSpec, BondSpec, Element, OrderedGraph, Point2D

type Edit = tuple[Literal["unsaturate", "heteroatom", "subdivide", "contract"], str]


def _frozen(candidate: Outline) -> set[str]:
    protected_points = {
        edge.points[index] for edge in candidate.source.edges for index in edge.landmarks
    }
    return {atom for atoms in candidate.node_atoms.values() for atom in atoms} | {
        atom.id
        for atom, point in zip(
            candidate.molecule.graph.atoms, candidate.molecule.graph.coordinates, strict=True
        )
        if ":" in atom.id or point in protected_points or atom.chirality != "unspecified"
    }


def ordered_edits(candidate: Outline, policy: MoleculePolicy, iteration: int) -> list[Edit]:
    """Select edit sites by stable identity and seed."""
    graph = candidate.molecule.graph
    frozen = _frozen(candidate)
    trace_bonds = {item for trace in candidate.edge_traces.values() for item in trace.bond_ids}
    historical_bonds = {item for change in candidate.changes for item in change.bond_ids}
    attached: dict[str, list[BondSpec]] = {atom.id: [] for atom in graph.atoms}
    proposals: list[Edit] = []
    stereo_atoms = {atom.id for atom in graph.atoms if atom.chirality != "unspecified"}
    for bond in graph.bonds:
        if bond.stereo != "unspecified":
            stereo_atoms.update((bond.start, bond.end, *(bond.stereo_references or ())))
    for bond in graph.bonds:
        attached[bond.start].append(bond)
        attached[bond.end].append(bond)
        if (
            bond.id in trace_bonds
            and bond.id not in historical_bonds
            and bond.order == "single"
            and ":" not in bond.id
            and stereo_atoms.isdisjoint((bond.start, bond.end))
        ):
            proposals.append(("unsaturate", bond.id))
            if len(graph.atoms) < policy.max_heavy_atoms and "C" in policy.allowed_elements:
                proposals.append(("subdivide", bond.id))
    for atom in graph.atoms:
        incident = attached[atom.id]
        if (
            atom.id in frozen
            or atom.element != "C"
            or atom.isotope
            or atom.formal_charge
            or atom.radicals
        ):
            continue
        if len(incident) in {2, 3} and all(bond.order == "single" for bond in incident):
            proposals.append(("heteroatom", atom.id))
        if len(incident) == 2 and all(
            bond.id in trace_bonds
            and bond.id not in historical_bonds
            and bond.order == "single"
            and stereo_atoms.isdisjoint((bond.start, bond.end))
            for bond in incident
        ):
            proposals.append(("contract", atom.id))
    return sorted(
        proposals,
        key=lambda item: (
            derive_seed(
                candidate.seed,
                "edit",
                iteration,
                candidate.molecule.report.canonical_smiles or "",
                *item,
            ),
            item,
        ),
    )


def movable_trace_atoms(candidate: Outline) -> dict[str, str]:
    """Associate free internal atoms with their source edge for coordinate refinement."""
    frozen = _frozen(candidate)
    return {
        atom: edge
        for edge, trace in candidate.edge_traces.items()
        for atom in trace.atom_ids[1:-1]
        if atom not in frozen
    }


def apply_edit(candidate: Outline, edit: Edit, policy: MoleculePolicy) -> Outline | None:
    """Build a separate validated candidate or return no result for an inapplicable edit."""
    kind, identifier = edit
    graph = candidate.molecule.graph
    atoms = list(graph.atoms)
    bonds = list(graph.bonds)
    points = list(graph.coordinates)
    traces = dict(candidate.edge_traces)
    if kind == "heteroatom":
        index = candidate.molecule.atom_indices[identifier]
        degree = sum(identifier in (bond.start, bond.end) for bond in bonds)
        options: tuple[Element, ...] = ("N", "O") if degree == 2 else ("N",)
        element = next((value for value in options if value in policy.allowed_elements), None)
        if element is None:
            return None
        atoms[index] = atoms[index].model_copy(update={"element": element})
    elif kind == "unsaturate":
        if "double" not in policy.allowed_bonds:
            return None
        index = candidate.molecule.bond_indices[identifier]
        bonds[index] = bonds[index].model_copy(update={"order": "double"})
    elif kind == "subdivide":
        index = candidate.molecule.bond_indices[identifier]
        old = bonds[index]
        identifier_atom = f"{identifier}:subdivided"
        start = points[candidate.molecule.atom_indices[old.start]]
        end = points[candidate.molecule.atom_indices[old.end]]
        midpoint: Point2D = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
        atoms.append(AtomSpec(id=identifier_atom, element="C"))
        points.append(midpoint)
        added = BondSpec(id=f"{identifier}:subdivision", start=identifier_atom, end=old.end)
        bonds[index] = old.model_copy(update={"end": identifier_atom})
        bonds.append(added)
        for edge, trace in traces.items():
            if identifier in trace.bond_ids:
                i = trace.bond_ids.index(identifier)
                connection = (
                    (identifier, added.id)
                    if trace.atom_ids[i] == old.start
                    else (added.id, identifier)
                )
                traces[edge] = EdgeTrace(
                    (*trace.atom_ids[: i + 1], identifier_atom, *trace.atom_ids[i + 1 :]),
                    (*trace.bond_ids[:i], *connection, *trace.bond_ids[i + 1 :]),
                )
    else:
        containing = [
            (edge, trace) for edge, trace in traces.items() if identifier in trace.atom_ids[1:-1]
        ]
        if len(containing) != 1:
            return None
        edge, trace = containing[0]
        i = trace.atom_ids.index(identifier)
        first, last = trace.atom_ids[i - 1], trace.atom_ids[i + 1]
        if first == last or any({bond.start, bond.end} == {first, last} for bond in bonds):
            return None
        replaced, removed = trace.bond_ids[i - 1 : i + 1]
        bonds = [
            BondSpec(id=replaced, start=first, end=last) if bond.id == replaced else bond
            for bond in bonds
            if bond.id != removed
        ]
        index = candidate.molecule.atom_indices[identifier]
        atoms.pop(index)
        points.pop(index)
        traces[edge] = EdgeTrace(
            trace.atom_ids[:i] + trace.atom_ids[i + 1 :],
            (*trace.bond_ids[: i - 1], replaced, *trace.bond_ids[i + 1 :]),
        )
    built = build_molecule(
        OrderedGraph(atoms=tuple(atoms), bonds=tuple(bonds), coordinates=tuple(points)), policy
    )
    return replace(candidate, molecule=built, edge_traces=MappingProxyType(traces))
