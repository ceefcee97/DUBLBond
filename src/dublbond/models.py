"""Versioned value objects shared by geometry and molecular validation."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

type StableId = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:-]+$")]
type Point2D = tuple[FiniteFloat, FiniteFloat]
type Element = Literal["H", "B", "C", "N", "O", "F", "Si", "P", "S", "Cl", "Br", "I"]
type BondOrder = Literal["single", "double", "triple", "aromatic"]
type SchemaVersion = Annotated[int, Field(ge=1, le=1)]
type Connectivity = Literal["strict_connected", "prefer_connected", "preserve_components"]


class SchemaModel(BaseModel):
    """Strict value object with explicit field semantics."""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, frozen=True)


class AtomSpec(SchemaModel):
    """Atom identity, with chirality relative to the ordered incident bond list."""

    id: StableId
    element: Element
    isotope: Annotated[int, Field(ge=0)] = 0
    formal_charge: int = 0
    explicit_hydrogens: Annotated[int, Field(ge=0)] = 0
    no_implicit: bool = False
    radicals: Annotated[int, Field(ge=0)] = 0
    chirality: Literal["unspecified", "cw", "ccw"] = "unspecified"


class BondSpec(SchemaModel):
    """Bond identity and, for specified E/Z stereo, one reference atom per end."""

    id: StableId
    start: StableId
    end: StableId
    order: BondOrder = "single"
    stereo: Literal["unspecified", "E", "Z"] = "unspecified"
    stereo_references: tuple[StableId, StableId] | None = None


class OrderedGraph(SchemaModel):
    """Molecular graph with one artistic coordinate for each atom in stored order."""

    schema_version: SchemaVersion = 1
    atoms: tuple[AtomSpec, ...]
    bonds: tuple[BondSpec, ...]
    coordinates: tuple[Point2D, ...]


class Diagnostic(SchemaModel):
    """An actionable validation finding associated with stable graph IDs."""

    code: str
    message: str
    affected_ids: tuple[StableId, ...] = ()


class PotentialStereo(SchemaModel):
    """A potentially stereogenic atom or bond in the sanitized graph."""

    id: StableId
    kind: Literal["atom", "bond"]
    specified: bool


class ValidationReport(SchemaModel):
    """Hard validation outcome and properties measured on a sanitized molecule."""

    valid: bool
    errors: tuple[Diagnostic, ...] = ()
    warnings: tuple[Diagnostic, ...] = ()
    canonical_smiles: str | None = None
    formula: str | None = None
    heavy_atoms: int | None = None
    hydrogens: int | None = None
    components: int | None = None
    net_charge: int | None = None
    radicals: int | None = None
    stereo: tuple[PotentialStereo, ...] = ()
    plausibility_score: Annotated[float, Field(ge=0, le=100)] | None = None
    plausibility_alerts: tuple[str, ...] = ()
