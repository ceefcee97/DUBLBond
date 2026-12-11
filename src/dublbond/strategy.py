"""Seeded outline, scaffold, and hybrid selection with shared hard validation."""

from dataclasses import replace
from math import dist, exp

from rdkit import Chem

from .budget import Budget
from .chemistry import MoleculePolicy, MoleculeValidationError, build_molecule
from .config import GenerationSettings, derive_seed
from .fragments import CompiledFragment, FragmentError
from .generation import GenerationInfeasible, Outline, generate_outline
from .geometry import GeometryGraph
from .grafting import graft, graft_junction
from .libraries import Palette, fragment_allowed, palette_smarts
from .models import Diagnostic


def _policy(palette: Palette, settings: GenerationSettings) -> MoleculePolicy:
    return palette.policy.model_copy(
        update={
            "max_heavy_atoms": settings.max_heavy_atoms,
            "connectivity": settings.connectivity,
        }
    )


def _with_plausibility(candidate: Outline) -> Outline:
    """Evaluate a small descriptive alert catalogue without changing selection order."""
    molecule = candidate.molecule.as_rdkit()
    alerts = []
    penalty = 0.0
    for name, pattern, weight in (
        ("unsaturated_three_membered_ring", "[C;r3]=[C;r3]", 0.16),
        ("multiply_bonded_four_membered_ring", "[C;r4]#[C;r4]", 0.20),
        ("adjacent_radicals", "[#6].[#6]", 0.06),
    ):
        if name == "adjacent_radicals":
            count = sum(
                bond.GetBeginAtom().GetNumRadicalElectrons() > 0
                and bond.GetEndAtom().GetNumRadicalElectrons() > 0
                for bond in molecule.GetBonds()
            )
        else:
            query = Chem.MolFromSmarts(pattern)
            assert query is not None
            count = len(molecule.GetSubstructMatches(query, maxMatches=32))
        if count:
            alerts.append(name)
            penalty += weight * count
    report = candidate.molecule.report.model_copy(
        update={
            "plausibility_score": 100 * exp(-penalty),
            "plausibility_alerts": tuple(alerts),
        }
    )
    return replace(candidate, molecule=replace(candidate.molecule, report=report))


def _position_candidates(parent: Outline, seed: int) -> list[tuple[str, int]]:
    positions = []
    for edge in parent.source.edges:
        trace = parent.edge_traces[edge.id]
        center = (len(trace.bond_ids) - 1) / 2
        length = sum(
            dist(first, second) for first, second in zip(edge.points, edge.points[1:], strict=False)
        )
        for index in range(len(trace.bond_ids)):
            key = (
                -edge.importance,
                -length,
                abs(center - index),
                derive_seed(seed, edge.id, index),
            )
            positions.append((key, edge.id, index))
    return [(identifier, index) for _, identifier, index in sorted(positions)]


def _template_order(
    library: tuple[CompiledFragment, ...],
    palette: Palette,
    settings: GenerationSettings,
    custom_ids: set[str],
    budget: Budget | None = None,
    *,
    has_ring: bool,
) -> list[CompiledFragment]:
    eligible = [
        item
        for item in library
        if len(item.template.ports) == 2
        and all("single" in port.bond_orders for port in item.template.ports)
        and fragment_allowed(item, palette)
        and (settings.mode != "outline" or "linker" in item.template.roles)
    ]

    def preference(fragment: CompiledFragment) -> tuple[bool, bool, bool, bool, float, int]:
        item = fragment.template
        ring_preferred = settings.mode == "scaffold" or (settings.mode == "hybrid" and has_ring)
        return (
            item.id not in custom_ids,
            ring_preferred != ("ring" in item.roles),
            not bool(set(item.preferences).intersection(palette.preferred_tags)),
            not (settings.prefer_linear_motifs and "linear" in item.preferences),
            -item.weight,
            derive_seed(settings.random_seed, "fragment", item.id),
        )

    return sorted(eligible, key=preference)


def generate_candidates(
    source: GeometryGraph,
    settings: GenerationSettings,
    palette: Palette,
    library: tuple[CompiledFragment, ...],
    *,
    custom_ids: set[str],
    budget: Budget | None = None,
) -> tuple[tuple[Outline, ...], tuple[Diagnostic, ...]]:
    """Build seeded candidates and apply the palette after every possible graft."""
    policy = _policy(palette, settings)
    queries = palette_smarts(palette)
    if budget is not None and not budget.consume():
        raise GenerationInfeasible(
            budget.reason or "cancelled", "Generation stopped before the first candidate."
        )
    parent = generate_outline(
        source,
        resolution=settings.molecular_resolution,
        max_heavy_atoms=settings.max_heavy_atoms,
        connectivity=settings.connectivity,
        seed=settings.random_seed,
    )
    try:
        clean_parent = build_molecule(parent.molecule.graph, policy)
        baseline = (
            None if any(clean_parent.as_rdkit().HasSubstructMatch(q) for q in queries) else parent
        )
    except MoleculeValidationError:
        baseline = None
    candidates: list[Outline] = []
    used = set()
    positions = _position_candidates(parent, settings.random_seed)
    templates = _template_order(
        library, palette, settings, custom_ids, has_ring=bool(source.cycle_rank)
    )
    if settings.mode in {"scaffold", "hybrid"} and not custom_ids:
        network = source.as_multigraph()
        junctions = [
            item
            for item in library
            if "junction" in item.template.roles and fragment_allowed(item, palette)
        ]
        junctions.sort(
            key=lambda item: (
                not bool(set(item.template.preferences).intersection(palette.preferred_tags)),
                derive_seed(settings.random_seed, "junction", item.template.id),
            )
        )
        for node in sorted(source.nodes, key=lambda item: (-item.importance, item.id)):
            if len(parent.node_atoms[node.id]) != 1 or not 3 <= network.degree(node.id) <= 6:
                continue
            for template in junctions:
                if len(template.template.ports) != network.degree(node.id):
                    continue
                if budget is not None and not budget.consume():
                    break
                try:
                    candidate = graft_junction(parent, template, node.id, policy)
                except (FragmentError, MoleculeValidationError):
                    continue
                if any(candidate.molecule.as_rdkit().HasSubstructMatch(q) for q in queries):
                    continue
                key = (
                    candidate.molecule.report.canonical_smiles,
                    candidate.molecule.graph.coordinates,
                )
                if key not in used:
                    used.add(key)
                    candidates.append(_with_plausibility(replace(candidate, mode=settings.mode)))
                if len(candidates) >= settings.num_candidates:
                    return tuple(candidates), ()
    attempts = 0
    max_attempts = max(40, 8 * settings.num_candidates)
    for edge_id, index in positions:
        if len(candidates) >= settings.num_candidates or attempts >= max_attempts:
            break
        for template in templates:
            if len(candidates) >= settings.num_candidates or attempts >= max_attempts:
                break
            if budget is not None and not budget.consume():
                break
            attempts += 1
            if (
                len(parent.molecule.graph.atoms) + template.as_rdkit().GetNumHeavyAtoms()
                > settings.max_heavy_atoms
            ):
                continue
            try:
                candidate = graft(
                    parent,
                    template,
                    edge_id,
                    index,
                    policy,
                    reverse=bool(
                        derive_seed(settings.random_seed, edge_id, index, template.template.id) & 1
                    ),
                )
            except (FragmentError, MoleculeValidationError):
                continue
            if any(candidate.molecule.as_rdkit().HasSubstructMatch(q) for q in queries):
                continue
            key = (candidate.molecule.report.canonical_smiles, candidate.molecule.graph.coordinates)
            if key in used:
                continue
            used.add(key)
            candidates.append(_with_plausibility(replace(candidate, mode=settings.mode)))

    diagnostics = []
    if baseline is not None and (
        len(candidates) < settings.num_candidates or settings.num_candidates > 1
    ):
        if len(candidates) >= settings.num_candidates:
            candidates.pop()
        candidates.append(_with_plausibility(baseline))
        if settings.mode != "outline" and len(candidates) == 1:
            diagnostics.append(
                Diagnostic(
                    code="fragment_fallback",
                    message="No eligible fitted fragment was found. Used the direct outline.",
                )
            )
    if not candidates:
        raise GenerationInfeasible(
            "palette_infeasible", "No candidate met the selected palette and attachment rules."
        )
    if len(candidates) < settings.num_candidates:
        diagnostics.append(
            Diagnostic(
                code="candidate_shortfall",
                message=f"Returned {len(candidates)} of {settings.num_candidates} requested candidates.",
            )
        )
    return tuple(candidates), tuple(diagnostics)
