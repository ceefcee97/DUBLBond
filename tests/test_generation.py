"""Check topology, provenance, atom budget, and usable direct candidates."""

from itertools import pairwise
from xml.etree import ElementTree

import networkx as nx
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from benchmarks.fixtures.manual import DESIGNS, design, graph, radial
from benchmarks.manual_generation import render_lines
from dublbond.generation import GenerationInfeasible, generate_outline
from dublbond.geometry import GeometryEdge, GeometryGraph


def topology(graph: nx.Graph) -> tuple[int, int]:
    components = nx.number_connected_components(graph)
    return components, graph.number_of_edges() - graph.number_of_nodes() + components


@pytest.mark.parametrize("name", DESIGNS)
def test_fixtures_contract_back_to_the_original_multigraph(name: str) -> None:
    source = design(name)
    before = source.model_dump_json()
    result = generate_outline(source, connectivity="preserve_components")
    assert result.source.model_dump_json() == before
    assert result.molecule.report.valid
    assert result.molecule.report.canonical_smiles
    assert result.molecule.report.heavy_atoms <= 250
    molecular = result.molecule.graph
    network = nx.Graph()
    network.add_nodes_from(atom.id for atom in molecular.atoms)
    bonds = {item.id: frozenset((item.start, item.end)) for item in molecular.bonds}
    network.add_edges_from(tuple(pair) for pair in bonds.values())
    assert topology(network) == topology(source.as_multigraph())
    assert len(bonds) == network.number_of_edges()
    assert max(dict(network.degree).values()) <= 4
    used = set()
    for node in source.nodes:
        assert nx.is_tree(network.subgraph(result.node_atoms[node.id]))
    for change in result.changes:
        assert change.kind == "junction_expansion"
        used.update(change.bond_ids)
    for edge in source.edges:
        trace = result.edge_traces[edge.id]
        assert trace.atom_ids[0] in result.node_atoms[edge.start]
        assert trace.atom_ids[-1] in result.node_atoms[edge.end]
        for bond, endpoints in zip(trace.bond_ids, pairwise(trace.atom_ids), strict=True):
            assert bonds[bond] == frozenset(endpoints)
            assert bond not in used
            used.add(bond)
    assert used == set(bonds)
    root = ElementTree.fromstring(render_lines(result))
    assert len(root.findall(".//{http://www.w3.org/2000/svg}line")) == len(bonds)


def test_landmarks_are_reserved_before_any_extra_bonds() -> None:
    source = design("square")
    with pytest.raises(GenerationInfeasible) as invalid:
        generate_outline(source, max_heavy_atoms=3, resolution=0.0)
    assert invalid.value.diagnostic.code == "atom_budget"
    feasible = generate_outline(source, max_heavy_atoms=4, resolution=1.0)
    assert set(feasible.molecule.graph.coordinates) == {(0, 0), (1, 0), (1, 1), (0, 1)}


def test_parallel_edges_use_only_the_internal_atoms_they_need() -> None:
    highest_landmark = ("a", "b", ((0.5, 0.8),), (1,))
    direct = ("a", "b", (), ())
    source = graph({"a": (0.0, 0.5), "b": (1.0, 0.5)}, (highest_landmark, direct))
    result = generate_outline(source, max_heavy_atoms=3)
    assert result.molecule.report.heavy_atoms == 3
    assert len(result.edge_traces["e0"].bond_ids) == 2
    assert len(result.edge_traces["e1"].bond_ids) == 1


@given(st.integers(min_value=3, max_value=20))
def test_junction_can_preserve_all_arms_with_minimum_atom_budget(degree: int) -> None:
    reserved = max(1, (degree - 1) // 2)
    source = radial(degree)
    result = generate_outline(source, max_heavy_atoms=reserved + degree)
    assert result.molecule.report.heavy_atoms == reserved + degree
    assert result.molecule.report.components == 1
    assert len(result.node_atoms["center"]) == reserved
    assert len(result.edge_traces) == degree
    with pytest.raises(GenerationInfeasible):
        generate_outline(source, max_heavy_atoms=reserved + degree - 1)


def test_connectivity_modes_record_bridges_without_changing_source() -> None:
    near = design("disconnected")
    preserve = generate_outline(near, connectivity="preserve_components")
    preferred = generate_outline(near)
    assert preserve.molecule.report.components == 2
    assert preferred.molecule.report.components == 1
    (change,) = preferred.changes
    assert change.kind == "component_bridge"
    assert change.source_nodes == ("b", "c")
    assert near.model_dump_json() == preferred.source.model_dump_json()

    far = graph({"a": (0.0, 0.0), "b": (1.0, 0.0)}, ())
    assert generate_outline(far).molecule.report.components == 2
    assert generate_outline(far, connectivity="strict_connected").molecule.report.components == 1
    coincident = graph({"a": (0.0, 0.0), "b": (0.0, 0.0)}, ())
    with pytest.raises(GenerationInfeasible) as error:
        generate_outline(coincident, connectivity="strict_connected")
    assert error.value.diagnostic.code == "connectivity"


def test_seed_and_budget_make_placement_reproducible() -> None:
    source = design("line")
    regenerated = GeometryGraph.model_validate_json(source.model_dump_json())
    fine = generate_outline(source, seed=42, resolution=1.0, max_heavy_atoms=12)
    assert (
        fine.molecule.graph
        == generate_outline(regenerated, seed=42, resolution=1.0, max_heavy_atoms=12).molecule.graph
    )
    assert fine.molecule.report.heavy_atoms == 12
    coarse = generate_outline(source, seed=42, resolution=0.0)
    assert coarse.molecule.report.heavy_atoms < fine.molecule.report.heavy_atoms


def test_rejects_malformed_geometry() -> None:
    with pytest.raises(ValidationError, match="positive, finite length"):
        GeometryEdge(id="e", start="a", end="b", points=((0.0, 0.0), (0.0, 0.0)))
    original = design("line")
    with pytest.raises(ValidationError, match="endpoints"):
        GeometryGraph(
            nodes=original.nodes, edges=(original.edges[0].model_copy(update={"end": "left"}),)
        )
