"""Versioned application settings and deterministic sub-seeds."""

import hashlib
import json
import re
from collections.abc import Hashable
from typing import Annotated, Any, Literal, Self

import yaml
from pydantic import Field, PositiveInt, model_validator
from yaml.nodes import MappingNode
from yaml.tokens import AliasToken, AnchorToken

from .models import Connectivity, Element, SchemaModel, SchemaVersion, StableId

type UnitInterval = Annotated[float, Field(ge=0.0, le=1.0)]
type Seed = Annotated[int, Field(ge=0, lt=2**64)]
type ExportFormat = Literal["svg", "png", "mol", "sdf", "smiles", "cxsmiles", "json"]


class PreprocessingSettings(SchemaModel):
    """Image tracing and conservative cleanup settings."""

    tracing_mode: Literal["centerline", "contour"] = "centerline"
    detail_level: UnitInterval = 0.8
    threshold_method: Literal["otsu", "manual", "sauvola"] = "otsu"
    manual_threshold: Annotated[int, Field(ge=0, le=255)] | None = None
    polarity: Literal["auto", "dark_on_light", "light_on_dark"] = "auto"
    noise_removal: Literal["conservative", "off"] = "conservative"
    gap_repair: bool = False
    svg_strategy: Literal["native_with_raster_fallback", "native", "raster"] = (
        "native_with_raster_fallback"
    )

    @model_validator(mode="after")
    def check_manual_threshold(self) -> Self:
        if (self.threshold_method == "manual") != (self.manual_threshold is not None):
            raise ValueError(
                "A manual threshold is required exactly when manual tracing is selected."
            )
        return self


class GeometrySettings(SchemaModel):
    """Source graph interpretation and optional feature importance overrides."""

    crossing_policy: Literal["connected_with_alternatives", "connected", "independent"] = (
        "connected_with_alternatives"
    )
    preserve_topology: bool = True
    protect_landmarks: bool = True
    detect_symmetry: bool = True
    generate_bridge_candidates: bool = True
    importance_overrides: dict[StableId, UnitInterval] = Field(default_factory=dict)


class GenerationSettings(SchemaModel):
    """Molecular strategy, palette, atom budget, and deterministic seed."""

    mode: Literal["outline", "scaffold", "hybrid"] = "hybrid"
    palette: StableId = "mixed_organic"
    molecular_resolution: UnitInterval = 0.6
    max_heavy_atoms: PositiveInt = 250
    connectivity: Connectivity = "prefer_connected"
    num_candidates: PositiveInt = 20
    random_seed: Seed = 42
    prefer_linear_motifs: bool = True


class ScoreWeights(SchemaModel):
    """Nonnegative ranking weights that the scorer can normalize."""

    visual_similarity: Annotated[float, Field(ge=0.0)] = 0.70
    depiction_quality: Annotated[float, Field(ge=0.0)] = 0.20
    topology_preservation: Annotated[float, Field(ge=0.0)] = 0.05
    symmetry_preservation: Annotated[float, Field(ge=0.0)] = 0.05
    chemical_plausibility: Annotated[float, Field(ge=0.0)] = 0.00

    @model_validator(mode="after")
    def check_weights(self) -> Self:
        if not any(self.model_dump().values()):
            raise ValueError("At least one score weight must be positive.")
        return self


class OptimizationSettings(SchemaModel):
    """Ranking and refinement settings."""

    effort: Literal["quick", "standard", "thorough", "custom"] = "standard"
    optimize_coordinates: bool = True
    weights: ScoreWeights = Field(default_factory=ScoreWeights)
    connectivity_preference_window: Annotated[float, Field(ge=0.0, le=100.0)] = 3.0
    diversity: Literal["both", "chemical", "artistic", "off"] = "both"
    method: Literal["greedy", "beam"] = "beam"
    beam_width: Annotated[int, Field(ge=1, le=100)] | None = None
    iterations: Annotated[int, Field(ge=1, le=200)] | None = None
    evaluation_budget: PositiveInt | None = None
    coordinate_budget: Annotated[int, Field(ge=0)] | None = None
    time_limit: Annotated[float, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def check_custom_budget(self) -> Self:
        if self.effort == "custom" and not all(
            (self.beam_width, self.iterations, self.evaluation_budget)
        ):
            raise ValueError(
                "Custom effort requires beam width, iterations, and an evaluation budget."
            )
        return self


class RenderingSettings(SchemaModel):
    """Display settings that are independent of chemical identity."""

    layout: Literal["artistic", "conventional"] = "artistic"
    atom_display: Literal["skeletal", "condensed", "expanded"] = "skeletal"
    aromatic_style: Literal["kekule", "circle"] = "kekule"
    color_scheme: Literal["monochrome", "element", "custom"] = "monochrome"
    background: str = "white"
    padding: Annotated[float, Field(ge=0, lt=0.5)] = 0.10
    line_width: Annotated[float, Field(gt=0, le=20)] = 2.0
    multiple_bond_spacing: Annotated[float, Field(gt=0, le=1)] = 0.15
    font: Literal["telex", "roboto"] = "telex"
    font_size: Annotated[int, Field(ge=6, le=160)] | None = None
    element_colors: dict[Element, str] = Field(default_factory=dict)
    bond_color: str | None = None
    title: Annotated[str, Field(max_length=160)] | None = None
    include_formula: bool = False
    include_smiles: bool = False


class PrintSize(SchemaModel):
    """Exact output dimensions in inches or centimeters."""

    width: Annotated[float, Field(gt=0)]
    height: Annotated[float, Field(gt=0)]
    unit: Literal["in", "cm"] = "in"


class ExportSettings(SchemaModel):
    """Default output formats and options."""

    formats: Annotated[tuple[ExportFormat, ...], Field(min_length=1)] = (
        "svg",
        "png",
        "mol",
        "smiles",
    )
    molfile_version: Literal["V3000", "V2000"] = "V3000"
    dpi: Annotated[int, Field(ge=1, le=109_092_169)] = 300
    width_pixels: PositiveInt | None = None
    height_pixels: PositiveInt | None = None
    print_size: PrintSize | None = None
    include_metadata: bool = False
    explicit_hydrogens: bool = False

    def dimensions(self) -> tuple[int, int]:
        """Resolve pixels and enforce the full output canvas limit before allocation."""
        if self.print_size is not None:
            if self.width_pixels is not None or self.height_pixels is not None:
                raise ValueError("Choose pixel dimensions or print dimensions.")
            factor = self.dpi if self.print_size.unit == "in" else self.dpi / 2.54
            width, height = (
                round(self.print_size.width * factor),
                round(self.print_size.height * factor),
            )
        elif self.width_pixels is not None and self.height_pixels is not None:
            width, height = self.width_pixels, self.height_pixels
        elif self.width_pixels is not None or self.height_pixels is not None:
            raise ValueError("Both pixel dimensions are required.")
        else:
            width, height = 640, 640
        if min(width, height) < 1 or width * height > 100_000_000:
            raise ValueError("Artwork must have a positive canvas of at most 100 megapixels.")
        return width, height

    @model_validator(mode="after")
    def check_dimensions(self) -> Self:
        self.dimensions()
        return self


class Config(SchemaModel):
    """Shared version-one DUBLBond configuration."""

    schema_version: SchemaVersion = 1
    preprocessing: PreprocessingSettings = Field(default_factory=PreprocessingSettings)
    geometry: GeometrySettings = Field(default_factory=GeometrySettings)
    generation: GenerationSettings = Field(default_factory=GenerationSettings)
    optimization: OptimizationSettings = Field(default_factory=OptimizationSettings)
    rendering: RenderingSettings = Field(default_factory=RenderingSettings)
    export: ExportSettings = Field(default_factory=ExportSettings)
    debug: bool = False


class _ConfigLoader(yaml.SafeLoader):
    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        keys: set[str] = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in keys:
                raise ValueError("Configuration keys must be unique strings.")
            keys.add(key)
        return super().construct_mapping(node, deep=deep)


# Use the JSON-compatible boolean tokens, leaving names such as "off" as strings.
_ConfigLoader.yaml_implicit_resolvers = {
    key: [(tag, pattern) for tag, pattern in resolvers if tag != "tag:yaml.org,2002:bool"]
    for key, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_ConfigLoader.add_implicit_resolver(
    "tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$", re.IGNORECASE), list("tTfF")
)


def load_config(text: str) -> Config:
    """Load a bounded JSON or YAML configuration with strict, versioned fields."""
    if len(text.encode("utf-8")) > 64 * 1024:
        raise ValueError("Configuration exceeds 64 KiB.")
    try:
        if any(isinstance(token, (AliasToken, AnchorToken)) for token in yaml.scan(text)):
            raise ValueError("Configuration anchors and aliases are unsupported.")
        data = yaml.load(text, Loader=_ConfigLoader)
        encoded = json.dumps(data, allow_nan=False)
    except (yaml.YAMLError, TypeError, RecursionError) as exc:
        raise ValueError("Invalid JSON or YAML configuration.") from exc
    return Config.model_validate_json(encoded)


def derive_seed(seed: int, *parts: str | int) -> int:
    """Derive an unsigned 64-bit sub-seed from a versioned, ordered task key."""
    if not 0 <= seed < 2**64:
        raise ValueError("Seed must be an unsigned 64-bit integer.")
    key = json.dumps(["dublbond.seed.v1", seed, *parts], ensure_ascii=True, separators=(",", ":"))
    return int.from_bytes(hashlib.sha256(key.encode("ascii")).digest()[:8])
