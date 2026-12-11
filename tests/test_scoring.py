"""Verify fixed-canvas behavior and deterministic connectivity ranking."""

from dataclasses import replace

import pytest

from benchmarks.fixtures.manual import design, graph
from dublbond.chemistry import build_molecule
from dublbond.config import OptimizationSettings, ScoreWeights
from dublbond.generation import generate_outline
from dublbond.scoring import ScoreContext, ScoredCandidate, rank_candidates, score_candidate


def test_identical_source_scores_higher_than_displaced_or_shortened_ink() -> None:
    source = design("line")
    identical = generate_outline(source, max_heavy_atoms=2)
    base = score_candidate(identical, render_pixels=256)
    assert base.visual_similarity == pytest.approx(100.0)
    assert base.geometry.coverage[0].recall == 1
    original = identical.molecule.graph

    moved = original.model_copy(update={"coordinates": ((0.0, 0.75), (1.0, 0.75))})
    displaced = replace(identical, molecule=build_molecule(moved))
    new_score = score_candidate(displaced, context=ScoreContext(source), render_pixels=256)
    assert new_score.visual_similarity < base.visual_similarity
    assert new_score.geometry.source_to_candidate > 0.2

    shortened = original.model_copy(update={"coordinates": ((0.0, 0.5), (0.5, 0.5))})
    less = replace(identical, molecule=build_molecule(shortened))
    partial = score_candidate(less, render_pixels=256)
    assert partial.geometry.coverage[-1].recall < partial.geometry.coverage[-1].precision


def test_optional_metrics_renormalize_without_invented_symmetry_or_plausibility():
    candidate = generate_outline(design("line"), max_heavy_atoms=2)
    report = score_candidate(candidate, render_pixels=128)
    assert report.symmetry_preservation is None and report.chemical_plausibility is None
    assert report.total == pytest.approx(
        (
            0.7 * report.visual_similarity
            + 0.2 * report.depiction_quality
            + 0.05 * report.topology_preservation
        )
        / 0.95
    )
    weights = ScoreWeights(
        visual_similarity=0,
        depiction_quality=0,
        topology_preservation=0,
        symmetry_preservation=1,
        chemical_plausibility=0,
    )
    with pytest.raises(ValueError, match="applicable"):
        score_candidate(candidate, weights, render_pixels=128)


def test_exact_three_point_window_and_stable_order() -> None:
    source = graph({"a": (0.0, 0.5), "b": (1.0, 0.5)}, ())
    separate = generate_outline(source, connectivity="preserve_components")
    joined = generate_outline(source, connectivity="strict_connected")
    reference = score_candidate(separate, render_pixels=128)
    best = ScoredCandidate(separate, reference.model_copy(update={"total": 80}))
    boundary = ScoredCandidate(joined, reference.model_copy(update={"total": 77}))
    beyond = ScoredCandidate(joined, reference.model_copy(update={"total": 76.99}))
    for trial in [(best, beyond, boundary), (boundary, best, beyond)]:
        assert rank_candidates(trial) == (boundary, best, beyond)
        assert rank_candidates(trial, OptimizationSettings(), prefer_connected=False)[0] == best


def test_search_returns_valid_partial_without_exceeding_shared_budget() -> None:
    from dublbond import generate, load_config

    source = b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><path d="M 4 40 H 95" stroke="black"/></svg>'
    config = load_config(
        "generation: {num_candidates: 5}\n"
        "optimization: {effort: custom, beam_width: 2, iterations: 2, evaluation_budget: 1, coordinate_budget: 0}"
    )
    result = generate(source, config=config)
    assert result.status == "partial"
    assert result.search is not None and result.search.termination == "budget"
    assert result.search.discrete_evaluations == 1
    assert len(result.candidates) == 1 and result.best_candidate.molecule.report.valid
    cancelled = generate(source, config=config, cancellation=lambda: True)
    assert cancelled.status == "partial" and cancelled.candidates == ()
    assert cancelled.search is not None and cancelled.search.termination == "cancelled"


def test_optimizer_preserves_protected_endpoints_and_best_exact_score() -> None:
    from dublbond.config import Config, GenerationSettings
    from dublbond.libraries import PALETTES
    from dublbond.search import optimize_candidates

    source = design("line")
    direct = generate_outline(source, max_heavy_atoms=10, seed=24)
    config = Config(
        generation=GenerationSettings(max_heavy_atoms=14, num_candidates=2, random_seed=24),
        optimization=OptimizationSettings(
            effort="quick", evaluation_budget=12, coordinate_budget=3
        ),
    )
    one = optimize_candidates((direct,), config, PALETTES["hydrocarbon"], reference_pixels=256)
    two = optimize_candidates((direct,), config, PALETTES["hydrocarbon"], reference_pixels=256)
    assert one == two
    assert 0 < one.discrete_evaluations <= 12 and one.coordinate_evaluations <= 3
    assert one.candidates[0].score.total >= score_candidate(direct, render_pixels=256).total
    anchors = {atom for atoms in direct.node_atoms.values() for atom in atoms}
    points = dict(
        zip(
            [item.id for item in direct.molecule.graph.atoms],
            direct.molecule.graph.coordinates,
            strict=True,
        )
    )
    for item in one.candidates:
        assert item.candidate.molecule.report.valid
        assert all(
            item.candidate.molecule.graph.coordinates[item.candidate.molecule.atom_indices[anchor]]
            == points[anchor]
            for anchor in anchors
        )


def test_editing_and_validation_do_not_mutate_the_parent() -> None:
    from dublbond.chemistry import MoleculePolicy
    from dublbond.edits import apply_edit

    parent = generate_outline(design("line"), max_heavy_atoms=8)
    policy = MoleculePolicy(max_heavy_atoms=10)
    original = parent.molecule.graph.model_dump_json()
    chosen = parent.edge_traces["e0"].bond_ids[2]
    longer = apply_edit(parent, ("subdivide", chosen), policy)
    assert longer is not None and longer.molecule.report.heavy_atoms == 9
    assert len(longer.edge_traces["e0"].bond_ids) == len(parent.edge_traces["e0"].bond_ids) + 1
    removed = apply_edit(parent, ("contract", parent.edge_traces["e0"].atom_ids[2]), policy)
    assert removed is not None and removed.molecule.report.heavy_atoms == 7
    assert parent.molecule.graph.model_dump_json() == original


def test_reranking_reuses_raw_metrics_and_preserves_molecular_graph():
    from dublbond import rerank_candidates

    candidate = generate_outline(design("line"), max_heavy_atoms=9)
    score = score_candidate(candidate, render_pixels=128)
    weights = ScoreWeights(
        visual_similarity=0,
        depiction_quality=0,
        topology_preservation=1,
        symmetry_preservation=0,
        chemical_plausibility=0,
    )
    (item,) = rerank_candidates(
        (ScoredCandidate(candidate, score),), OptimizationSettings(weights=weights)
    )
    assert item.candidate is candidate
    assert item.score.geometry == score.geometry
    assert item.score.total == score.topology_preservation == 100
