"""End-to-end line-art conversion and its public result."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .chemistry import validate_molecule as validate_molecule
from .config import Config
from .generation import GenerationInfeasible, Outline, generate_outline
from .geometry import GeometryGraph
from .geometry_debug import write_geometry_debug
from .graph_builder import build_geometry_graph as build_geometry_graph
from .models import Diagnostic
from .output import export_artwork as export_artwork
from .output import export_molecule as export_molecule
from .output import render_molecule as render_molecule
from .preprocessing import preprocess_image as preprocess_image
from .preprocessing.models import GeometryDocument


@dataclass(frozen=True, slots=True)
class GenerationResult:
    """A conversion outcome with actual candidate and source data."""

    status: Literal["completed", "infeasible"]
    config: Config
    document: GeometryDocument
    geometry: GeometryGraph
    candidates: tuple[Outline, ...]
    diagnostics: tuple[Diagnostic, ...]

    @property
    def best_candidate(self) -> Outline | None:
        """Return the selected baseline candidate, if there is one."""
        return self.candidates[0] if self.candidates else None


def generate(
    source: Path | str | bytes,
    *,
    config: Config | None = None,
    debug_directory: Path | None = None,
) -> GenerationResult:
    """Convert SVG, PNG, or JPEG line art into a valid direct molecular outline.

    The M4 baseline produces a single validated hydrocarbon candidate where
    feasible. The planned hybrid mode uses this outline path at this milestone.
    """
    config = config if config is not None else Config()
    settings = config.generation
    if settings.mode == "scaffold":
        raise ValueError(
            "Scaffold generation requires the fragment milestone. Choose outline for this baseline."
        )
    if settings.palette not in {"hydrocarbon", "mixed_organic"}:
        raise ValueError("This baseline supports the hydrocarbon and mixed_organic palettes.")
    debug = debug_directory if config.debug else None
    document = preprocess_image(source, config.preprocessing, debug_directory=debug)
    geometry = build_geometry_graph(document, config.geometry)
    if debug is not None:
        write_geometry_debug(geometry, debug)
    diagnostics = list(document.diagnostics)
    try:
        candidate = generate_outline(
            geometry,
            max_heavy_atoms=settings.max_heavy_atoms,
            resolution=settings.molecular_resolution,
            connectivity=settings.connectivity,
            seed=settings.random_seed,
        )
    except GenerationInfeasible as exc:
        diagnostics.append(exc.diagnostic)
        return GenerationResult("infeasible", config, document, geometry, (), tuple(diagnostics))
    if settings.mode == "hybrid":
        diagnostics.append(
            Diagnostic(
                code="direct_baseline",
                message="This baseline uses direct outline generation before fragment assembly.",
            )
        )
    if settings.num_candidates > 1:
        diagnostics.append(
            Diagnostic(
                code="candidate_shortfall",
                message=f"The direct baseline returned 1 of {settings.num_candidates} requested candidates.",
            )
        )
    return GenerationResult(
        "completed", config, document, geometry, (candidate,), tuple(diagnostics)
    )
