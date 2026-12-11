"""Verify graph construction, identity, policies, and ID integrity."""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from rdkit import Chem

from dublbond import AtomSpec, BondSpec, OrderedGraph
from dublbond.chemistry import (
    MoleculePolicy,
    MoleculeValidationError,
    build_molecule,
    validate_molecule,
)
from dublbond.models import BondOrder, Element


def chain(elements: tuple[Element, ...], orders: tuple[BondOrder, ...] = ()) -> OrderedGraph:
    return OrderedGraph(
        atoms=tuple(AtomSpec(id=f"a{i}", element=item) for i, item in enumerate(elements)),
        bonds=tuple(
            BondSpec(
                id=f"b{i}", start=f"a{i}", end=f"a{i + 1}", order=orders[i] if orders else "single"
            )
            for i in range(len(elements) - 1)
        ),
        coordinates=tuple((float(i), float(i % 2)) for i in range(len(elements))),
    )


def ring(length: int, orders: tuple[BondOrder, ...] = ()) -> OrderedGraph:
    graph = chain(("C",) * length, orders[: length - 1])
    closure = BondSpec(
        id=f"b{length - 1}",
        start=f"a{length - 1}",
        end="a0",
        order=orders[-1] if orders else "single",
    )
    return graph.model_copy(update={"bonds": (*graph.bonds, closure)})


def codes(graph: OrderedGraph, policy: MoleculePolicy | None = None) -> set[str]:
    result = validate_molecule(graph, policy)
    assert not result.valid
    return {issue.code for issue in result.errors}


def test_real_rdkit_molecule_has_stable_mappings_and_detached_art() -> None:
    graph = chain(("O", "C", "C"))
    reconstructed = OrderedGraph.model_validate_json(graph.model_dump_json())
    assert reconstructed == graph
    built = build_molecule(reconstructed)
    assert built.report.canonical_smiles == "CCO"
    assert built.report.formula == "C2H6O"
    assert built.report.hydrogens == 6
    assert built.atom_indices == {"a0": 0, "a1": 1, "a2": 2}
    assert built.bond_indices == {"b0": 0, "b1": 1}
    copy = built.as_rdkit()
    assert not copy.GetConformer().Is3D()
    for atom_id, index in built.atom_indices.items():
        assert copy.GetAtomWithIdx(index).GetProp("dublbond_id") == atom_id
        assert tuple(copy.GetConformer().GetAtomPosition(index)) == (*graph.coordinates[index], 0.0)
    for bond_id, index in built.bond_indices.items():
        assert copy.GetBondWithIdx(index).GetProp("dublbond_id") == bond_id
    copy.GetAtomWithIdx(0).SetIsotope(18)
    copy.GetConformer().SetAtomPosition(0, (4, 4, 0))
    assert built.as_rdkit().GetAtomWithIdx(0).GetIsotope() == 0
    assert tuple(built.as_rdkit().GetConformer().GetAtomPosition(0)) == (0, 0, 0)


def test_rdkit_enforces_valence_and_palette_on_sanitized_bonds() -> None:
    pentavalent = chain(("C",) * 6).model_copy(
        update={"bonds": tuple(BondSpec(id=f"b{i}", start="a0", end=f"a{i}") for i in range(1, 6))}
    )
    assert codes(pentavalent) == {"rdkit_sanitization"}
    assert codes(chain(("C", "C", "O"), ("single", "triple"))) == {"rdkit_sanitization"}
    assert codes(chain(("C", "N")), MoleculePolicy(allowed_elements=("C", "H"))) == {
        "element_policy"
    }
    assert codes(chain(("C", "C")), MoleculePolicy(max_heavy_atoms=1)) == {"atom_budget"}
    benzene = ring(6, ("single", "double") * 3)
    assert (
        build_molecule(benzene, MoleculePolicy(allowed_bonds=("aromatic",))).report.canonical_smiles
        == "c1ccccc1"
    )
    assert codes(benzene, MoleculePolicy(allowed_bonds=("single", "double"))) == {"bond_policy"}


def test_rejects_bad_ids_endpoints_and_multiple_bonds() -> None:
    graph = chain(("C", "C"))
    malformed = graph.model_copy(
        update={
            "coordinates": ((0.0, 0.0),),
            "bonds": (
                graph.bonds[0],
                BondSpec(id="b0", start="a1", end="a0"),
                BondSpec(id="self", start="a0", end="a0"),
                BondSpec(id="unknown", start="a0", end="missing"),
            ),
        }
    )
    assert codes(malformed) == {
        "coordinate_count",
        "duplicate_bond_id",
        "duplicate_bond",
        "self_bond",
        "missing_endpoint",
    }
    assert "duplicate_atom_id" in codes(graph.model_copy(update={"atoms": (graph.atoms[0],) * 2}))
    with pytest.raises(MoleculeValidationError) as error:
        build_molecule(malformed)
    assert not error.value.report.valid


def test_schema_rejects_dummy_query_and_nonfinite_coordinates() -> None:
    for invalid in ("*", "[#6]"):
        with pytest.raises(ValidationError):
            AtomSpec.model_validate({"id": "q", "element": invalid})
    with pytest.raises(ValidationError):
        BondSpec.model_validate({"id": "q", "start": "a", "end": "b", "order": "query"})
    with pytest.raises(ValidationError):
        OrderedGraph(atoms=(), bonds=(), coordinates=((float("inf"), 0.0),))


def test_charge_radical_and_connectivity_policies_are_independent() -> None:
    ammonium = AtomSpec(
        id="a0", element="N", formal_charge=1, explicit_hydrogens=4, no_implicit=True
    )
    graph = OrderedGraph(atoms=(ammonium,), bonds=(), coordinates=((0.0, 0.0),))
    assert codes(graph) == {"net_charge_policy"}
    assert build_molecule(graph, MoleculePolicy(net_charge=1)).report.formula == "H4N+"
    chloride = AtomSpec(id="a1", element="Cl", formal_charge=-1, no_implicit=True)
    salt = OrderedGraph(atoms=(ammonium, chloride), bonds=(), coordinates=((0.0, 0.0), (1.0, 0.0)))
    report = build_molecule(salt).report
    assert report.components == 2 and report.net_charge == 0
    assert {item.code for item in report.warnings} == {"separate_charged_components"}
    assert codes(salt, MoleculePolicy(connectivity="strict_connected")) == {"connectivity_policy"}
    assert codes(salt, MoleculePolicy(allowed_atom_charges=(0,))) == {"atom_charge_policy"}

    methyl = AtomSpec(id="a0", element="C", explicit_hydrogens=3, no_implicit=True, radicals=1)
    radical = graph.model_copy(update={"atoms": (methyl,)})
    assert codes(radical) == {"radical_policy"}
    assert build_molecule(radical, MoleculePolicy(allow_radicals=True)).report.radicals == 1
    undeclared = radical.model_copy(update={"atoms": (methyl.model_copy(update={"radicals": 0}),)})
    assert codes(undeclared, MoleculePolicy(allow_radicals=True)) == {"changed_atom_state"}


@pytest.mark.parametrize(
    ("stereo", "smiles"), [("E", "F/C=C/F"), ("Z", r"F/C=C\F"), ("unspecified", "FC=CF")]
)
def test_double_bond_identity_is_independent_of_drawing(stereo: str, smiles: str) -> None:
    graph = chain(("F", "C", "C", "F"), ("single", "double", "single"))
    replacement = BondSpec.model_validate(
        {
            "id": "b1",
            "start": "a1",
            "end": "a2",
            "order": "double",
            "stereo": stereo,
            "stereo_references": ("a0", "a3") if stereo != "unspecified" else None,
        }
    )
    selected = graph.model_copy(update={"bonds": (graph.bonds[0], replacement, graph.bonds[2])})
    built = build_molecule(selected)
    assert built.report.canonical_smiles == smiles
    assert [(item.id, item.specified) for item in built.report.stereo] == [
        ("b1", stereo != "unspecified")
    ]
    altered = selected.model_copy(
        update={"coordinates": ((-2.0, 4.0), (0.0, 0.0), (1.0, 0.0), (3.0, 4.0))}
    )
    assert build_molecule(altered).report.canonical_smiles == smiles


def test_tetrahedral_identity_and_invalid_stereo_references() -> None:
    atoms = (
        AtomSpec(id="center", element="C", chirality="cw"),
        AtomSpec(id="fluorine", element="F"),
        AtomSpec(id="chlorine", element="Cl"),
        AtomSpec(id="bromine", element="Br"),
        AtomSpec(id="iodine", element="I"),
    )
    bonds = tuple(
        BondSpec(id=f"b{i}", start="center", end=atom.id) for i, atom in enumerate(atoms[1:])
    )
    graph = OrderedGraph(atoms=atoms, bonds=bonds, coordinates=((0.0, 0.0),) * 5)
    clockwise = build_molecule(graph).report.canonical_smiles
    opposite = graph.model_copy(
        update={"atoms": (atoms[0].model_copy(update={"chirality": "ccw"}), *atoms[1:])}
    )
    counterclockwise = build_molecule(opposite).report.canonical_smiles
    assert clockwise and counterclockwise and "@" in clockwise and clockwise != counterclockwise
    invalid_tetrahedral = graph.model_copy(
        update={"atoms": (*atoms[:4], atoms[-1].model_copy(update={"element": "Br"}))}
    )
    assert codes(invalid_tetrahedral) == {"changed_atom_stereo"}
    wrong_bond = bonds[0].model_copy(
        update={"stereo": "E", "stereo_references": ("bromine", "iodine")}
    )
    assert codes(graph.model_copy(update={"bonds": (wrong_bond, *bonds[1:])})) == {
        "invalid_stereo_references"
    }


def test_large_rings_and_extended_unsaturation_remain_eligible() -> None:
    assert build_molecule(ring(24)).report.heavy_atoms == 24
    assert (
        build_molecule(
            chain(("C",) * 16, ("triple", "single") * 7 + ("triple",))
        ).report.heavy_atoms
        == 16
    )
    assert build_molecule(chain(("C",) * 10, ("double",) * 9)).report.heavy_atoms == 10


@given(st.integers(min_value=1, max_value=36))
def test_feasible_carbon_trees_always_sanitize_and_round_trip(size: int) -> None:
    frame = chain(("C",) * size)
    graph = frame.model_copy(
        update={
            "bonds": tuple(
                BondSpec(id=f"b{i}", start=f"a{(i - 1) // 2}", end=f"a{i}") for i in range(1, size)
            )
        }
    )
    built = build_molecule(graph, MoleculePolicy(connectivity="strict_connected"))
    assert built.report.heavy_atoms == size
    assert built.report.hydrogens == 2 * size + 2
    assert built.report.components == 1
    decoded = Chem.MolFromSmiles(built.report.canonical_smiles)
    assert decoded.GetNumAtoms() == size and decoded.GetNumBonds() == size - 1
    assert (
        build_molecule(OrderedGraph.model_validate_json(graph.model_dump_json())).report
        == built.report
    )


def test_absolute_e_stereo_survives_mixed_priority_reference_atoms() -> None:
    atoms = tuple(
        AtomSpec(id=f"a{i}", element=element)
        for i, element in enumerate(("F", "C", "C", "Cl", "Br", "I"))
    )
    bonds = (
        BondSpec(id="b0", start="a0", end="a1"),
        BondSpec(id="b2", start="a2", end="a3"),
        BondSpec(id="b3", start="a1", end="a4"),
        BondSpec(id="b4", start="a2", end="a5"),
    )
    smiles = set()
    for references in [("a0", "a3"), ("a0", "a5"), ("a4", "a5")]:
        alkene = BondSpec(
            id="b1", start="a1", end="a2", order="double", stereo="E", stereo_references=references
        )
        graph = OrderedGraph(atoms=atoms, bonds=(*bonds, alkene), coordinates=((0.0, 0.0),) * 6)
        built = build_molecule(graph)
        assert built.as_rdkit().GetBondWithIdx(4).GetProp("_CIPCode") == "E"
        smiles.add(built.report.canonical_smiles)
    assert smiles == {"F/C(Br)=C(/Cl)I"}


def test_explicit_isotope_hydrogen_is_preserved() -> None:
    original = chain(("C", "H"))
    isotope = original.atoms[1].model_copy(update={"isotope": 2})
    graph = original.model_copy(update={"atoms": (original.atoms[0], isotope)})
    built = build_molecule(graph, MoleculePolicy(max_heavy_atoms=1))
    assert built.report.heavy_atoms == 1
    assert built.report.hydrogens == 4
    assert built.report.canonical_smiles == "[2H]C"
    assert built.as_rdkit().GetAtomWithIdx(1).GetIsotope() == 2


def test_invalid_aromatic_assignment_cannot_pass_sanitization() -> None:
    assert codes(ring(5, ("aromatic",) * 5)) == {"rdkit_sanitization"}
