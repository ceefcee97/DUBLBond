"""Bounded greedy or beam search over validated graph and coordinate edits."""

from contextlib import nullcontext
from dataclasses import dataclass, replace
from math import dist

from rdkit import Chem, rdBase
from shapely.geometry import LineString, Point

from .budget import Budget, Termination, resolve_effort
from .chemistry import MoleculePolicy, MoleculeValidationError, build_molecule
from .config import Config
from .edits import apply_edit, movable_trace_atoms, ordered_edits
from .generation import Outline
from .libraries import Palette, palette_smarts
from .models import Point2D
from .scoring import (
    ScoreContext,
    ScoredCandidate,
    diversify_candidates,
    rank_candidates,
    score_candidate,
)
from .strategy import _with_plausibility


@dataclass(frozen=True, slots=True)
class SearchSummary:
    """Observed work and reason for ending the search."""

    candidates: tuple[ScoredCandidate, ...]
    discrete_evaluations: int
    coordinate_evaluations: int
    termination: Termination
    reference_pixels: int


def _refine(
    item: ScoredCandidate,
    config: Config,
    context: ScoreContext,
    policy: MoleculePolicy,
    budget: Budget,
    pixels: int,
) -> ScoredCandidate:
    candidate = item.candidate
    paths = {edge.id: LineString(edge.points) for edge in candidate.source.edges}
    free = movable_trace_atoms(candidate)
    if not free:
        return item
    graph = candidate.molecule.graph
    current = graph.coordinates
    targets: list[Point2D] = []
    for atom, point in zip(graph.atoms, current, strict=True):
        if atom.id not in free:
            targets.append(point)
            continue
        line = paths[free[atom.id]]
        snap = line.interpolate(line.project(Point(point)))
        delta = dist(point, (snap.x, snap.y))
        ratio = min(1.0, 0.03 / delta) if delta else 0.0
        targets.append(
            (point[0] + ratio * (snap.x - point[0]), point[1] + ratio * (snap.y - point[1]))
        )
    best = item
    for fraction in (0.35, 0.65, 1.0):
        if not budget.consume_coordinates():
            break
        trial = tuple(
            (x + fraction * (u - x), y + fraction * (v - y))
            for (x, y), (u, v) in zip(current, targets, strict=True)
        )
        expected = graph.model_copy(update={"coordinates": trial})
        try:
            built = build_molecule(expected, policy)
        except MoleculeValidationError:
            continue
        if built.report.canonical_smiles != candidate.molecule.report.canonical_smiles:
            continue
        branched = replace(candidate, molecule=replace(built, report=candidate.molecule.report))
        score = score_candidate(
            branched, config.optimization.weights, context=context, render_pixels=pixels
        )
        if score.total > best.score.total:
            best = ScoredCandidate(branched, score)
    return best


def _key(candidate: Outline) -> tuple[str | None, tuple[Point2D, ...]]:
    return candidate.molecule.report.canonical_smiles, candidate.molecule.graph.coordinates


def _allowed(candidate: Outline, queries: tuple[Chem.Mol, ...]) -> bool:
    molecule = candidate.molecule.as_rdkit()
    return not any(molecule.HasSubstructMatch(query) for query in queries)


def optimize_candidates(
    candidates: tuple[Outline, ...],
    config: Config,
    palette: Palette,
    *,
    budget: Budget | None = None,
    reference_pixels: int = 1024,
) -> SearchSummary:
    """Optimize valid seeds deterministically within effort and cancellation limits."""
    budget = (
        budget
        if budget is not None
        else Budget(resolve_effort(config.optimization), time_limit=config.optimization.time_limit)
    )
    if not candidates:
        return SearchSummary(
            (), budget.attempted, budget.refined, budget.reason or "finished", reference_pixels
        )
    options = config.optimization
    policy = palette.policy.model_copy(
        update={
            "max_heavy_atoms": config.generation.max_heavy_atoms,
            "connectivity": config.generation.connectivity,
        }
    )
    queries = palette_smarts(palette)
    context = ScoreContext(candidates[0].source)
    preferred_connection = config.generation.connectivity == "prefer_connected"
    width = 1 if options.method == "greedy" else budget.limits.beam_width
    result_limit = config.generation.num_candidates
    archive_size = max(result_limit * 2, width * 4)
    coarse = min(192, reference_pixels)
    score_early = []
    seen = set()
    for candidate in candidates:
        if (
            _key(candidate) not in seen
            and candidate.molecule.report.valid
            and _allowed(candidate, queries)
        ):
            seen.add(_key(candidate))
            score_early.append(
                ScoredCandidate(
                    candidate,
                    score_candidate(
                        candidate, options.weights, context=context, render_pixels=coarse
                    ),
                )
            )
    archive = rank_candidates(tuple(score_early), options, prefer_connected=preferred_connection)
    if not archive:
        return SearchSummary(
            (), budget.attempted, budget.refined, budget.reason or "finished", reference_pixels
        )
    beam = archive[:width]
    stagnant = 0
    max_score = max(item.score.total for item in beam)
    for iteration in range(budget.limits.iterations):
        if budget.stopped():
            break
        next_items = list(beam)
        for parent in beam:
            valid_proposals = 0
            for choice in ordered_edits(parent.candidate, policy, iteration):
                if valid_proposals >= 4 or not budget.consume():
                    break
                try:
                    with nullcontext() if config.debug else rdBase.BlockLogs():
                        edited = apply_edit(parent.candidate, choice, policy)
                except MoleculeValidationError:
                    continue
                if edited is None or _key(edited) in seen or not _allowed(edited, queries):
                    continue
                seen.add(_key(edited))
                valid_proposals += 1
                updated = _with_plausibility(edited)
                next_items.append(
                    ScoredCandidate(
                        updated,
                        score_candidate(
                            updated, options.weights, context=context, render_pixels=coarse
                        ),
                    )
                )
        beam = rank_candidates(tuple(next_items), options, prefer_connected=preferred_connection)[
            :width
        ]
        best = max(item.score.total for item in beam)
        stagnant = 0 if best > max_score + 0.01 else stagnant + 1
        max_score = max(best, max_score)
        known = {_key(item.candidate): item for item in (*archive, *next_items)}
        archive = rank_candidates(
            tuple(known.values()), options, prefer_connected=preferred_connection
        )[:archive_size]
        if stagnant >= 3:
            break

    termination: Termination = budget.reason or ("stagnated" if stagnant >= 3 else "finished")
    priority = {_key(item.candidate): item.candidate for item in score_early[:result_limit]}
    priority.update(
        {_key(item.candidate): item.candidate for item in archive[: result_limit + min(width, 4)]}
    )
    pixels = coarse if termination in {"cancelled", "time_limit"} else reference_pixels
    final = []
    for candidate in priority.values():
        if budget.reason is None and budget.stopped():
            termination = budget.reason or termination
            pixels = coarse
            break
        final.append(
            ScoredCandidate(
                candidate,
                score_candidate(candidate, options.weights, context=context, render_pixels=pixels),
            )
        )
    if pixels == coarse and termination in {"cancelled", "time_limit"}:
        final = list(archive[:result_limit])
    if options.optimize_coordinates and termination not in {"cancelled", "time_limit"}:
        ordering = rank_candidates(tuple(final), options, prefer_connected=preferred_connection)
        final = [
            _refine(item, config, context, policy, budget, pixels)
            if index < min(width, 4)
            else item
            for index, item in enumerate(ordering)
        ]
    ranked = rank_candidates(tuple(final), options, prefer_connected=preferred_connection)
    chosen = diversify_candidates(ranked, result_limit, options.diversity)
    return SearchSummary(
        chosen, budget.attempted, budget.refined, budget.reason or termination, pixels
    )
