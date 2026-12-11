"""Curated fragment and palette defaults for the molecular generation engine."""

from functools import cache
from math import hypot
from typing import Annotated

from pydantic import Field
from rdkit import Chem

from .chemistry import MoleculePolicy
from .fragments import CompiledFragment, FragmentRole, FragmentTemplate, Port, compile_fragment
from .models import SchemaModel, SchemaVersion, StableId

_STOCK: tuple[tuple[str, str, FragmentRole, tuple[str, ...]], ...] = (
    ("ethane-link", "[*:1]CC[*:2]", "linker", ("saturated",)),
    ("propane-link", "[*:1]CCC[*:2]", "linker", ("saturated",)),
    ("butane-link", "[*:1]CCCC[*:2]", "linker", ("saturated",)),
    ("vinylene", "[*:1]C=C[*:2]", "linker", ("conjugated",)),
    ("ethynylene", "[*:1]C#C[*:2]", "linker", ("linear",)),
    ("diynylene", "[*:1]C#CC#C[*:2]", "linker", ("linear",)),
    ("cumulene-link", "[*:1]C=C=C[*:2]", "linker", ("linear",)),
    ("propargylic-link", "[*:1]CC#C[*:2]", "linker", ("linear",)),
    ("benzene-ortho", "[*:1]c1c([*:2])cccc1", "ring", ("aromatic",)),
    ("benzene-meta", "[*:1]c1cc([*:2])ccc1", "ring", ("aromatic",)),
    ("benzene-para", "[*:1]c1ccc([*:2])cc1", "ring", ("aromatic", "linear")),
    ("benzene-three-way", "[*:1]c1cc([*:2])cc([*:3])c1", "junction", ("aromatic",)),
    ("pyridine", "[*:1]c1cnc([*:2])cc1", "ring", ("aromatic", "heteroatom")),
    ("pyrrole", "[*:1]c1cc([*:2])c[nH]1", "ring", ("aromatic", "heteroatom")),
    ("furan", "[*:1]c1cc([*:2])co1", "ring", ("aromatic", "heteroatom")),
    ("thiophene", "[*:1]c1cc([*:2])cs1", "ring", ("aromatic", "heteroatom")),
    ("naphthalene", "[*:1]c1ccc2cc([*:2])ccc2c1", "ring", ("aromatic", "fused")),
    ("cyclobutane", "[*:1]C1CC([*:2])C1", "ring", ("saturated",)),
    ("cyclopentane", "[*:1]C1CCC([*:2])C1", "ring", ("saturated",)),
    ("cyclohexane", "[*:1]C1CCC([*:2])CC1", "ring", ("saturated",)),
    ("piperazine", "[*:1]N1CCN([*:2])CC1", "ring", ("heteroatom",)),
    ("ether", "[*:1]O[*:2]", "linker", ("heteroatom",)),
    ("diether", "[*:1]OCCO[*:2]", "linker", ("heteroatom",)),
    ("thioether", "[*:1]S[*:2]", "linker", ("heteroatom",)),
    ("amine", "[*:1]N[*:2]", "linker", ("heteroatom",)),
    ("amide", "[*:1]C(=O)N[*:2]", "linker", ("heteroatom", "amide")),
    ("urea", "[*:1]NC(=O)N[*:2]", "linker", ("heteroatom", "amide")),
    ("ester", "[*:1]C(=O)O[*:2]", "linker", ("heteroatom",)),
    ("carbonate", "[*:1]OC(=O)O[*:2]", "linker", ("heteroatom",)),
    ("sulfone", "[*:1]S(=O)(=O)[*:2]", "linker", ("heteroatom",)),
    ("silane", "[*:1][SiH2][*:2]", "linker", ("heteroatom",)),
    ("borinic", "[*:1]B(O)[*:2]", "linker", ("heteroatom",)),
    ("phosphine", "[*:1]P(C)[*:2]", "linker", ("heteroatom",)),
    ("alanine-link", "[*:1]N[C@@H](C)C(=O)[*:2]", "linker", ("heteroatom", "amide")),
    ("methyl", "[*:1]C", "terminal", ("saturated",)),
    ("carboxyl", "[*:1]C(=O)O", "terminal", ("heteroatom",)),
    ("hydroxyl", "[*:1]O", "terminal", ("heteroatom",)),
    ("fluoro", "[*:1]F", "terminal", ("halogen",)),
    ("chloro", "[*:1]Cl", "terminal", ("halogen",)),
    ("bromo", "[*:1]Br", "terminal", ("halogen",)),
    ("iodo", "[*:1]I", "terminal", ("halogen",)),
    ("carbon-three-way", "[*:1]C([*:2])[*:3]", "junction", ("saturated",)),
)


class Palette(SchemaModel):
    """Versioned hard policy and independently applied fragment preferences."""

    schema_version: SchemaVersion = 1
    id: StableId
    name: Annotated[str, Field(min_length=1)]
    policy: MoleculePolicy = Field(default_factory=MoleculePolicy)
    preferred_tags: tuple[StableId, ...] = ()
    allowed_fragments: tuple[StableId, ...] | None = None
    banned_smarts: Annotated[tuple[str, ...], Field(max_length=64)] = ()


PALETTES = {
    item.id: item
    for item in (
        Palette(
            id="hydrocarbon", name="Hydrocarbon", policy=MoleculePolicy(allowed_elements=("C", "H"))
        ),
        Palette(id="aromatic", name="Aromatic", preferred_tags=("aromatic", "fused")),
        Palette(id="mixed_organic", name="Mixed organic", preferred_tags=("heteroatom",)),
        Palette(id="peptide_inspired", name="Peptide-inspired", preferred_tags=("amide",)),
    )
}


@cache
def builtin_fragments() -> tuple[CompiledFragment, ...]:
    """Return validated built-in fragment templates and detached-reference layouts."""
    result = []
    for identifier, smiles, role, tags in _STOCK:
        ports = tuple(
            Port(id=f"p{i}", map_number=i, direction=(1.0, 0.0))
            for i in range(1, smiles.count("[*:") + 1)
        )
        template = FragmentTemplate(
            id=identifier,
            name=identifier.replace("-", " ").capitalize(),
            mapped_smiles=smiles,
            ports=ports,
            roles=(role,),
            preferences=tags,
        )
        compiled = compile_fragment(template)
        directed = []
        for port in ports:
            x, y = compiled.coordinates[compiled.dummy_indices[port.id]]
            sx, sy = compiled.coordinates[compiled.neighbor_indices[port.id]]
            length = hypot(x - sx, y - sy)
            directed.append(
                port.model_copy(update={"direction": ((x - sx) / length, (y - sy) / length)})
            )
        # Directions are derived from the resolved reference conformer.
        result.append(
            CompiledFragment(
                template.model_copy(update={"ports": tuple(directed)}),
                compiled.dummy_indices,
                compiled.neighbor_indices,
                compiled.coordinates,
                compiled.as_rdkit(),
            )
        )
    return tuple(result)


def fragment_allowed(fragment: CompiledFragment, palette: Palette) -> bool:
    """Check an individual fragment against the basic palette whitelist."""
    if (
        palette.allowed_fragments is not None
        and fragment.template.id not in palette.allowed_fragments
    ):
        return False
    mol = fragment.as_rdkit()
    return all(
        not atom.GetAtomicNum() or atom.GetSymbol() in palette.policy.allowed_elements
        for atom in mol.GetAtoms()
    )


def palette_smarts(palette: Palette) -> tuple[Chem.Mol, ...]:
    """Compile bounded user restrictions without altering the ordered graph."""
    result = []
    for pattern in palette.banned_smarts:
        if not 1 <= len(pattern) <= 256:
            raise ValueError("Palette SMARTS must contain between 1 and 256 characters.")
        query = Chem.MolFromSmarts(pattern)
        if query is None or query.GetNumAtoms() > 32:
            raise ValueError(f"Palette has an invalid or oversized SMARTS: {pattern}")
        result.append(query)
    return tuple(result)
