"""End-to-end line-art conversion and its public result."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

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
from .output import export_molecule as export_molecule
from .output import render_molecule as render_molecule
from .preprocessing import preprocess_image as preprocess_image
from .preprocessing.models import GeometryDocument
from .strategy import generate_candidates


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
    palette: Palette | None = None,
    fragments: tuple[FragmentTemplate, ...] = (),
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
    document = preprocess_image(source, config.preprocessing, debug_directory=debug)
    geometry = build_geometry_graph(document, config.geometry)
    if debug is not None:
        write_geometry_debug(geometry, debug)
    diagnostics = list(document.diagnostics)
    try:
        candidates, messages = generate_candidates(
            geometry,
            settings,
            selected,
            (*custom, *stock),
            custom_ids={item.id for item in fragments},
        )
    except GenerationInfeasible as exc:
        diagnostics.append(exc.diagnostic)
        return GenerationResult("infeasible", config, document, geometry, (), tuple(diagnostics))
    diagnostics.extend(messages)
    return GenerationResult("completed", config, document, geometry, candidates, tuple(diagnostics))
