"""Check mapped fragment compilation, capping, stereo, and real assembly."""

import pytest
from rdkit import Chem

from dublbond.fragments import (
    Attachment,
    FragmentError,
    FragmentTemplate,
    Port,
    PortAddress,
    assemble_fragments,
    compile_fragment,
)
from dublbond.libraries import PALETTES, builtin_fragments, fragment_allowed


def template(smiles: str, number: int = 1, *, order="single", optional: bool = False):
    return FragmentTemplate(
        id="custom",
        name="Custom",
        mapped_smiles=smiles,
        roles=("linker",),
        ports=tuple(
            Port(
                id=f"p{i}",
                map_number=i,
                direction=(1.0, 0.0),
                bond_orders=(order,),
                required=not optional,
                cap="implicit_hydrogen" if optional else "forbidden",
            )
            for i in range(1, number + 1)
        ),
    )


def test_every_built_in_attaches_and_sanitizes() -> None:
    stock = builtin_fragments()
    assert len(stock) == 42
    assert {role for item in stock for role in item.template.roles} == {
        "linker",
        "junction",
        "ring",
        "terminal",
    }
    for item in stock:
        methyl = compile_fragment(template("[*:1]C"))
        parts = (item, *(methyl for _ in item.template.ports))
        bonds = tuple(
            Attachment(PortAddress(0, port.id), PortAddress(i, "p1"))
            for i, port in enumerate(item.template.ports, 1)
        )
        mol = assemble_fragments(parts, bonds)
        assert all(atom.GetAtomicNum() > 0 and not atom.HasQuery() for atom in mol.GetAtoms())
        assert Chem.MolFromSmiles(Chem.MolToSmiles(mol)) is not None
        assert mol.GetNumAtoms() >= 2
    assert set(PALETTES) == {"hydrocarbon", "aromatic", "mixed_organic", "peptide_inspired"}
    assert len([item for item in stock if fragment_allowed(item, PALETTES["hydrocarbon"])]) < len(
        stock
    )


@pytest.mark.parametrize(
    ("smiles", "order", "expected"), [("[*:1]=C", "double", "C=C"), ("[*:1]#C", "triple", "C#C")]
)
def test_multiple_bonds_attach_or_restore_full_hydrogen_valence(smiles, order, expected) -> None:
    instance = compile_fragment(template(smiles, order=order, optional=True))
    bond = Attachment(PortAddress(0, "p1"), PortAddress(1, "p1"), order)
    attached = assemble_fragments((instance, instance), (bond,))
    assert Chem.MolToSmiles(attached) == expected
    parent = Chem.MolToSmiles(instance.as_rdkit())
    capped = assemble_fragments((instance,), ())
    assert Chem.MolToSmiles(capped) == "C" and capped.GetAtomWithIdx(0).GetTotalNumHs() == 4
    assert Chem.MolToSmiles(instance.as_rdkit()) == parent


def test_mapped_repeated_templates_and_optional_caps_do_not_mutate_parents() -> None:
    ethoxy = compile_fragment(template("[*:1]OCC[*:2]", number=2, optional=True))
    methyl = compile_fragment(template("[*:1]C"))
    left = Attachment(PortAddress(0, "p1"), PortAddress(1, "p1"))
    assert Chem.MolToSmiles(assemble_fragments((ethoxy, methyl), (left,))) == "CCOC"
    both = (
        Attachment(PortAddress(0, "p2"), PortAddress(1, "p1")),
        Attachment(PortAddress(1, "p2"), PortAddress(2, "p1")),
    )
    assembled = assemble_fragments((ethoxy, ethoxy, methyl), both)
    assert Chem.MolToSmiles(assembled) == "CCCOCCO"
    identities = [atom.GetProp("dublbond_id") for atom in assembled.GetAtoms()]
    assert len(set(identities)) == len(identities)


def test_chiral_port_attachment_keeps_substitution_identity() -> None:
    stereofragment = compile_fragment(template("[*:1][C@H](F)Cl"))
    methyl = compile_fragment(template("[*:1]C"))
    bond = Attachment(PortAddress(0, "p1"), PortAddress(1, "p1"))
    result = assemble_fragments((stereofragment, methyl), (bond,))
    assert Chem.MolToSmiles(result) == "C[C@H](F)Cl"


@pytest.mark.parametrize(
    "invalid", ["[*:1]C.C", "[*:1]N[*:1]", "*CC", "[*:1](C)C", "[*:1]CC[*:2]", "[*:1][Xe]"]
)
def test_bad_fragments_raise_typed_errors(invalid: str) -> None:
    with pytest.raises(FragmentError):
        compile_fragment(template(invalid))


def test_missing_and_repeated_assignments_are_rejected() -> None:
    methyl = compile_fragment(template("[*:1]C"))
    with pytest.raises(FragmentError, match="Required port"):
        assemble_fragments((methyl,), ())
    bond = Attachment(PortAddress(0, "p1"), PortAddress(1, "p1"))
    with pytest.raises(FragmentError, match="unused"):
        assemble_fragments((methyl, methyl), (bond, bond))


def _line() -> bytes:
    return b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><path d="M 10 50 H 90" stroke="black"/></svg>'


def _junction() -> bytes:
    return b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><path d="M 20 20 L 50 50 L 80 20 M 50 50 V 85" stroke="black" fill="none"/></svg>'


def test_all_generation_strategies_are_seeded_and_apply_palette_preferences() -> None:
    from dublbond import generate, load_config

    modes = [
        (
            "outline",
            "hydrocarbon",
            _line(),
            {"ethynylene", "diynylene", "cumulene-link", "propargylic-link"},
        ),
        ("scaffold", "aromatic", _junction(), {"benzene-three-way"}),
        ("hybrid", "peptide_inspired", _line(), {"amide", "urea", "alanine-link"}),
        (
            "hybrid",
            "mixed_organic",
            _line(),
            {
                "ether",
                "amide",
                "urea",
                "ester",
                "amine",
                "borinic",
                "phosphine",
                "thioether",
                "sulfone",
                "silane",
                "diether",
                "carbonate",
                "alanine-link",
            },
        ),
    ]
    for mode, palette, source, preferred in modes:
        config = load_config(
            f"generation: {{mode: {mode}, palette: {palette}, num_candidates: 5, random_seed: 27}}"
        )
        first = generate(source, config=config, optimize=False)
        second = generate(source, config=config, optimize=False)
        assert len(first.candidates) == 5
        assert first.best_candidate is not None and first.best_candidate.mode == mode
        assert first.best_candidate.fragment_ids[0] in preferred
        assert [item.molecule.graph for item in first.candidates] == [
            item.molecule.graph for item in second.candidates
        ]
        assert len({item.molecule.report.canonical_smiles for item in first.candidates}) > 1
        assert all(
            item.molecule.report.valid and item.molecule.report.plausibility_score is not None
            for item in first.candidates
        )
        if mode == "scaffold":
            assert any(
                change.kind == "junction_scaffold" for change in first.best_candidate.changes
            )
            assert (
                len(
                    first.best_candidate.node_atoms[
                        next(
                            node.id
                            for node in first.geometry.nodes
                            if first.geometry.as_multigraph().degree(node.id) == 3
                        )
                    ]
                )
                == 6
            )


def test_custom_fragment_and_hard_palette_restrictions() -> None:
    from dublbond import generate, load_config
    from dublbond.chemistry import MoleculePolicy
    from dublbond.libraries import Palette

    custom = template("[*:1]OC[*:2]", number=2).model_copy(update={"id": "custom-ether"})
    settings = load_config("generation: {mode: hybrid, num_candidates: 1}")
    allowed = Palette(id="only-custom", name="Only Custom", allowed_fragments=("custom-ether",))
    chosen = generate(
        _line(), config=settings, optimize=False, palette=allowed, fragments=(custom,)
    )
    assert chosen.best_candidate is not None
    assert chosen.best_candidate.fragment_ids == ("custom-ether",)
    assert "O" in chosen.best_candidate.molecule.report.canonical_smiles
    assert chosen.config.generation.palette == "only-custom"

    prohibited = allowed.model_copy(update={"banned_smarts": ("[O]",)})
    fallback = generate(
        _line(), config=settings, optimize=False, palette=prohibited, fragments=(custom,)
    )
    assert fallback.best_candidate is not None
    assert fallback.best_candidate.fragment_ids == ()
    assert "O" not in fallback.best_candidate.molecule.report.canonical_smiles
    oxygen_only = allowed.model_copy(update={"policy": MoleculePolicy(allowed_elements=("O", "H"))})
    infeasible = generate(
        _line(), config=settings, optimize=False, palette=oxygen_only, fragments=(custom,)
    )
    assert infeasible.status == "infeasible"
    assert infeasible.diagnostics[-1].code == "palette_infeasible"


def test_fragment_library_rejects_an_impossible_declared_order() -> None:
    config = template("[*:1]C(F)(Cl)Br")
    port = config.ports[0].model_copy(update={"bond_orders": ("single", "double")})
    with pytest.raises(FragmentError, match="declared double"):
        compile_fragment(config.model_copy(update={"ports": (port,)}))
