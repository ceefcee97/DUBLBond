"""End-to-end line-art conversion and its public result."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .budget import Budget, resolve_effort
from .cache import PreparationCache
from .chemistry import validate_molecule as validate_molecule
from .config import Config
from .fragments import FragmentTemplate, compile_fragment
from .generation import GenerationInfeasible, Outline
from .geometry import GeometryGraph
from .geometry_debug import write_geometry_debug
from .graph_builder import build_geometry_graph as build_geometry_graph
from .libraries import PALETTES, Palette, builtin_fragments
from .models import Diagnostic
from .output import export_artwork as export_artwork
from .output import export_batch as export_batch
from .output import export_molecule as export_molecule
from .output import render_molecule as render_molecule
from .preprocessing import preprocess_image as preprocess_image
from .preprocessing.models import GeometryDocument
from .projects import load_project as load_project
from .projects import new_project as new_project
from .projects import save_project as save_project
from .scoring import rank_candidates as rank_candidates
from .scoring import rerank_candidates as rerank_candidates
from .scoring import score_candidate as score_candidate
from .search import SearchSummary
from .search import optimize_candidates as optimize_candidates
from .strategy import generate_candidates


@dataclass(frozen=True, slots=True)
class GenerationResult:
    """A conversion outcome with actual candidate and source data."""

    status: Literal["completed", "infeasible", "partial"]
    config: Config
    document: GeometryDocument
    geometry: GeometryGraph
    candidates: tuple[Outline, ...]
    diagnostics: tuple[Diagnostic, ...]
    search: SearchSummary | None = None
    palette_snapshot: Palette | None = None
    fragment_snapshots: tuple[FragmentTemplate, ...] = ()

    @property
    def best_candidate(self) -> Outline | None:
        """Return the selected baseline candidate, if there is one."""
        return self.candidates[0] if self.candidates else None


def generate(
    source: Path | str | bytes,
    *,
    config: Config | None = None,
    debug_directory: Path | None = None,
    palette: Palette | None = None,
    fragments: tuple[FragmentTemplate, ...] = (),
    optimize: bool = True,
    cancellation: Callable[[], bool] | None = None,
    progress: Callable[[int, int], None] | None = None,
    cache: PreparationCache | None = None,
) -> GenerationResult:
    """Convert SVG, PNG, or JPEG line art into validated candidate structures."""
    config = config if config is not None else Config()
    if palette is not None:
        generation = config.generation.model_copy(update={"palette": palette.id})
        config = config.model_copy(update={"generation": generation})
    settings = config.generation
    selected = palette if palette is not None else PALETTES.get(settings.palette)
    if selected is None:
        raise ValueError(f"Unknown palette {settings.palette}.")
    stock = builtin_fragments()
    custom = tuple(compile_fragment(template) for template in fragments)
    ids = [fragment.template.id for fragment in (*stock, *custom)]
    if len(ids) != len(set(ids)):
        raise ValueError("Fragment IDs must be unique across built-in and supplied templates.")
    debug = debug_directory if config.debug else None
    if cache is not None and debug is None:
        document, geometry = cache.prepare(source, config)
    else:
        document = preprocess_image(source, config.preprocessing, debug_directory=debug)
        geometry = build_geometry_graph(document, config.geometry)
    if debug is not None:
        write_geometry_debug(geometry, debug)
    diagnostics = list(document.diagnostics)
    budget = Budget(
        resolve_effort(config.optimization), cancellation, config.optimization.time_limit, progress
    )
    try:
        candidates, messages = generate_candidates(
            geometry,
            settings,
            selected,
            (*custom, *stock),
            custom_ids={item.id for item in fragments},
            budget=budget,
        )
    except GenerationInfeasible as exc:
        diagnostics.append(exc.diagnostic)
        status: Literal["partial", "infeasible"] = (
            "partial" if budget.reason is not None else "infeasible"
        )
        empty_search = SearchSummary(
            (), budget.attempted, budget.refined, budget.reason or "finished", 0
        )
        return GenerationResult(
            status, config, document, geometry, (), tuple(diagnostics), empty_search
        )
    diagnostics.extend(item for item in messages if item.code != "candidate_shortfall")
    search = optimize_candidates(candidates, config, selected, budget=budget) if optimize else None
    if search is not None:
        candidates = tuple(item.candidate for item in search.candidates)
    if len(candidates) < settings.num_candidates:
        diagnostics.append(
            Diagnostic(
                code="candidate_shortfall",
                message=f"Returned {len(candidates)} of {settings.num_candidates} requested candidates.",
            )
        )
    partial = budget.reason in {"cancelled", "time_limit"} or (
        budget.reason == "budget" and len(candidates) < settings.num_candidates
    )
    if partial:
        diagnostics.append(
            Diagnostic(
                code=budget.reason or "budget", message="Generation returned a partial result."
            )
        )
    used = {name for candidate in candidates for name in candidate.fragment_ids}
    snapshots = tuple(
        item.template for item in (*custom, *stock) if item in custom or item.template.id in used
    )
    return GenerationResult(
        "partial" if partial else "completed",
        config,
        document,
        geometry,
        candidates,
        tuple(diagnostics),
        search,
        selected,
        snapshots,
    )
