"""Source metadata and normalized geometric paths."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ..models import Diagnostic, Point2D, SchemaModel, SchemaVersion, StableId


class SourceImage(SchemaModel):
    """Image identity and oriented source viewport in source units."""

    sha256: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
    format: Literal["svg", "png", "jpeg"]
    width: Annotated[int, Field(gt=0)]
    height: Annotated[int, Field(gt=0)]


class GeometricPath(SchemaModel):
    """Ordered path in normalized y-up units with source provenance."""

    id: StableId
    points: Annotated[tuple[Point2D, ...], Field(min_length=1)]
    closed: bool
    origin: Literal["vector", "skeleton", "contour"]
    source_ref: str
    protected: tuple[int, ...] = ()

    @model_validator(mode="after")
    def check_path(self) -> Self:
        if self.closed and (len(self.points) < 4 or self.points[0] != self.points[-1]):
            raise ValueError("Closed geometric paths require at least three vertices and closure.")
        if self.protected != tuple(sorted(set(self.protected))) or any(
            not 0 < index < len(self.points) - 1 for index in self.protected
        ):
            raise ValueError("Protected indices must be ordered interior samples.")
        return self


class GeometryDocument(SchemaModel):
    """Image preprocessing result and reversible source coordinate frame."""

    schema_version: SchemaVersion = 1
    image: SourceImage
    source_bounds: tuple[float, float, float, float]
    source_scale: Annotated[float, Field(gt=0)]
    paths: Annotated[tuple[GeometricPath, ...], Field(min_length=1)]
    detail_level: Annotated[float, Field(ge=0, le=1)] = 0.8
    diagnostics: tuple[Diagnostic, ...] = ()


class ImageInputError(ValueError):
    """A bounded image adapter rejected its input."""

    def __init__(self, code: str, message: str) -> None:
        self.diagnostic = Diagnostic(code=code, message=message)
        super().__init__(message)
