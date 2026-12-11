"""SVG, PNG, and JPEG ingestion with a uniform path representation."""

import hashlib
from math import acos, hypot, radians
from pathlib import Path
from typing import Literal

from ..config import PreprocessingSettings
from ..coordinates import CoordinateFrame
from ..models import Diagnostic, Point2D
from .models import GeometricPath, GeometryDocument, ImageInputError, SourceImage
from .raster import clean_mask, debug_png, decode, threshold_image, trace_raster
from .svg import native_paths, parse_svg, preflight, rasterize

MAX_IMAGE_BYTES = 25 * 1024 * 1024
type Origin = Literal["vector", "skeleton", "contour"]
type SourceFormat = Literal["svg", "png", "jpeg"]
type RawPath = tuple[tuple[Point2D, ...], bool, str, Origin]


def _read_image(source: Path | str | bytes) -> bytes:
    if isinstance(source, bytes):
        data = source
    else:
        with Path(source).open("rb") as stream:
            data = stream.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageInputError("image_byte_limit", "Image exceeds the 25 MiB input limit.")
    return data


def _classify(data: bytes) -> SourceFormat:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<"):
        return "svg"
    raise ImageInputError("unsupported_format", "Expected SVG, PNG, or JPEG image bytes.")


def _corners(points: tuple[Point2D, ...]) -> tuple[int, ...]:
    corners = []
    for index, ((ax, ay), (bx, by), (cx, cy)) in enumerate(
        zip(points, points[1:], points[2:], strict=False), start=1
    ):
        ux, uy = bx - ax, by - ay
        vx, vy = cx - bx, cy - by
        length = hypot(ux, uy) * hypot(vx, vy)
        if length:
            cosine = max(-1.0, min(1.0, (ux * vx + uy * vy) / length))
            if acos(cosine) >= radians(30):
                corners.append(index)
    return tuple(corners)


def preprocess_image(
    source: Path | str | bytes,
    settings: PreprocessingSettings | None = None,
    *,
    debug_directory: Path | None = None,
) -> GeometryDocument:
    """Decode and trace supported input bytes, retaining a reversible normalization.

    Use an explicit debug directory to save derived grayscale, foreground, and
    centerline images where available. The ordinary path writes no debug files.
    """
    settings = settings if settings is not None else PreprocessingSettings()
    data = _read_image(source)
    kind = _classify(data)
    diagnostics: list[Diagnostic] = []
    raw: list[RawPath] = []
    raster: tuple[bytes, str] | None = None
    if kind == "svg":
        clean, unsupported_native, has_text = preflight(data)
        svg, width, height = parse_svg(clean)
        fallback = (
            settings.tracing_mode == "contour"
            or settings.svg_strategy == "raster"
            or unsupported_native
        )
        if fallback:
            if settings.svg_strategy == "native":
                raise ImageInputError(
                    "native_svg_unavailable", "This SVG requires the raster tracing backend."
                )
            if has_text:
                raise ImageInputError(
                    "svg_text_fonts",
                    "Text requires a configured font. Convert text to paths first.",
                )
            raster = rasterize(clean, width, height), "PNG"
            diagnostics.append(
                Diagnostic(code="svg_raster_fallback", message="SVG was rasterized before tracing.")
            )
        else:
            tolerance = max(width, height) * (0.0012 - 0.0009 * settings.detail_level)
            for points, closed, identifier, filled in native_paths(svg, tolerance):
                raw.append((points, closed, identifier, "vector"))
                if filled:
                    diagnostics.append(
                        Diagnostic(
                            code="filled_outline",
                            message=f"Traced the filled outline of {identifier}.",
                        )
                    )
    else:
        raster = data, kind.upper()

    if raster is not None:
        gray = decode(*raster)
        rows, columns = gray.shape
        if kind != "svg":
            width, height = columns, rows
        mask, removed_noise = clean_mask(gray, threshold_image(gray, settings), settings)
        if removed_noise is not None:
            diagnostics.append(removed_noise)
        traced, skeleton, changes = trace_raster(mask, settings)
        diagnostics.extend(changes)
        origin: Origin = "contour" if settings.tracing_mode == "contour" else "skeleton"
        x_scale, y_scale = width / columns, height / rows
        for index, (points, closed) in enumerate(traced):
            raw.append(
                (
                    tuple((x * x_scale, y * y_scale) for x, y in points),
                    closed,
                    f"raster-{index}",
                    origin,
                )
            )
        if debug_directory is not None:
            debug_directory.mkdir(parents=True, exist_ok=True)
            (debug_directory / "gray.png").write_bytes(debug_png(gray))
            (debug_directory / "foreground.png").write_bytes(debug_png(mask))
            if skeleton is not None:
                (debug_directory / "skeleton.png").write_bytes(debug_png(skeleton))

    if not raw:
        raise ImageInputError("empty_foreground", "No traceable foreground was found.")
    xs, ys = zip(*(point for points, _, _, _ in raw for point in points), strict=True)
    frame = CoordinateFrame.from_bounds((min(xs), min(ys), max(xs), max(ys)), source_y_down=True)
    paths = [
        GeometricPath(
            id=f"p{index}",
            points=tuple(frame.normalize(point) for point in points),
            closed=closed,
            origin=origin,
            source_ref=identifier,
            protected=_corners(points) if origin == "vector" else (),
        )
        for index, (points, closed, identifier, origin) in enumerate(raw)
    ]
    result = GeometryDocument(
        image=SourceImage(
            sha256=hashlib.sha256(data).hexdigest(), format=kind, width=width, height=height
        ),
        source_bounds=frame.bounds,
        source_scale=frame.scale,
        paths=tuple(paths),
        diagnostics=tuple(diagnostics),
        detail_level=settings.detail_level,
    )
    if debug_directory is not None:
        debug_directory.mkdir(parents=True, exist_ok=True)
        (debug_directory / "paths.json").write_text(
            result.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
    return result
