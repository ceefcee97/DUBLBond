"""Bounded SVG preflight and native curve extraction."""

import io
import re
from itertools import pairwise
from math import ceil, dist, isfinite
from typing import Any
from xml.etree import ElementTree as ET

import resvg_py
from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException
from svgelements import SVG, Close, Move, Path, Shape

from ..models import Point2D
from .models import ImageInputError

NS = "{http://www.w3.org/2000/svg}"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
MAX_ELEMENTS = 8_000
MAX_EXPANSION = 40_000
MAX_SAMPLES = 100_000
MAX_PIXELS = 25_000_000
SHAPES = {"line", "polyline", "polygon", "rect", "circle", "ellipse", "path"}
TAGS = SHAPES | {"svg", "g", "defs", "use", "title", "desc", "clipPath", "mask", "text", "tspan"}
PAINT = {"fill", "stroke"}
STYLE = PAINT | {
    "display",
    "visibility",
    "opacity",
    "fill-opacity",
    "stroke-opacity",
    "stroke-width",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-miterlimit",
    "stroke-dasharray",
    "stroke-dashoffset",
    "clip-path",
    "mask",
    "font-size",
    "font-family",
    "fill-rule",
    "clip-rule",
    "vector-effect",
}
ATTRIBUTES = STYLE | {
    "id",
    "d",
    "viewBox",
    "preserveAspectRatio",
    "transform",
    "points",
    "width",
    "height",
    "x",
    "x1",
    "x2",
    "y",
    "y1",
    "y2",
    "cx",
    "cy",
    "r",
    "rx",
    "ry",
    "href",
    XLINK_HREF,
    "style",
    "clipPathUnits",
    "maskUnits",
    "maskContentUnits",
    "version",
    "dx",
    "dy",
}
FALLBACK_TAGS = {"use", "text", "tspan", "clipPath", "mask"}
FALLBACK_STYLE = {"stroke-dasharray", "stroke-dashoffset", "clip-path", "mask", "vector-effect"}
ID = re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]{0,127}")
LOCAL_URL = re.compile(r"url\(\s*#([A-Za-z_][A-Za-z0-9_.:-]{0,127})\s*\)")
SAFE_VALUE = re.compile(r"[A-Za-z0-9.,()+#% \t\r\n-]{1,16384}")
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")


def preflight(data: bytes) -> tuple[str, bool, bool]:
    """Return reserialized SVG and whether native tracing or local text is required."""
    try:
        root = SafeET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (ET.ParseError, DefusedXmlException) as exc:
        raise ImageInputError(
            "unsafe_svg_xml", "The SVG XML is malformed or contains prohibited XML features."
        ) from exc
    if root.tag != NS + "svg":
        raise ImageInputError("invalid_svg", "Expected an SVG document with the SVG namespace.")

    ids: dict[str, ET.Element] = {}
    references: dict[ET.Element, tuple[tuple[str, str], ...]] = {}
    complexity: dict[ET.Element, int] = {}
    fallback = False
    text = False
    stack = [(root, 0)]
    while stack:
        element, depth = stack.pop()
        if len(references) >= MAX_ELEMENTS or depth > 32:
            raise ImageInputError("svg_limit", "SVG exceeds the allowed element count or depth.")
        tag = element.tag.removeprefix(NS)
        if not element.tag.startswith(NS) or tag not in TAGS:
            raise ImageInputError("unsafe_svg_element", f"SVG element {tag} is unsupported.")
        fallback |= tag in FALLBACK_TAGS
        text |= tag in {"text", "tspan"}
        refs = []
        weight = 1
        for raw_name, value in element.attrib.items():
            if raw_name not in ATTRIBUTES or len(value) > 16_384:
                raise ImageInputError(
                    "unsafe_svg_attribute", "SVG contains an unsupported or oversized attribute."
                )
            name = "href" if raw_name == XLINK_HREF else raw_name
            if name == "id":
                if ID.fullmatch(value) is None or value in ids:
                    raise ImageInputError(
                        "unsafe_svg_id", "SVG IDs must be unique local identifiers."
                    )
                ids[value] = element
                continue
            if name == "href":
                if tag != "use" or not value.startswith("#") or ID.fullmatch(value[1:]) is None:
                    raise ImageInputError(
                        "unsafe_svg_reference", "SVG references must point to local elements."
                    )
                refs.append(("*", value[1:]))
                continue
            declarations = [(name, value)]
            if name == "style":
                declarations = []
                for item in value.split(";"):
                    if not item.strip():
                        continue
                    key, separator, content = item.partition(":")
                    if not separator or key.strip() not in STYLE:
                        raise ImageInputError(
                            "unsafe_svg_style",
                            "SVG inline style contains an unsupported declaration.",
                        )
                    declarations.append((key.strip(), content.strip()))
            for key, content in declarations:
                fallback |= key in FALLBACK_STYLE and content.strip() != "none"
                if key in {"clip-path", "mask"} and content.strip() != "none":
                    match = LOCAL_URL.fullmatch(content.strip())
                    if match is None:
                        raise ImageInputError(
                            "unsafe_svg_reference", "Clip and mask references must be local."
                        )
                    refs.append(("clipPath" if key == "clip-path" else "mask", match[1]))
                    continue
                if not SAFE_VALUE.fullmatch(content) or "url" in content.lower():
                    raise ImageInputError(
                        "unsafe_svg_value", f"SVG attribute {key} contains unsupported values."
                    )
                values = NUMBER.findall(content)
                if key in {"d", "points", "transform"}:
                    weight += len(values)
                if any(abs(float(token)) > 1e7 for token in values):
                    raise ImageInputError("svg_limit", "SVG coordinate or transform is too large.")
        references[element] = tuple(refs)
        complexity[element] = weight
        stack.extend((child, depth + 1) for child in element)

    expanded: dict[ET.Element, int] = {}
    active: set[ET.Element] = set()

    def expansion(element: ET.Element) -> int:
        if element in active or len(active) > 48:
            raise ImageInputError(
                "svg_reference_cycle", "SVG has recursive or too deeply nested references."
            )
        if element in expanded:
            return expanded[element]
        active.add(element)
        targets = list(element)
        for expected, name in references[element]:
            target = ids.get(name)
            if target is None or (expected != "*" and target.tag != NS + expected):
                raise ImageInputError(
                    "unsafe_svg_reference", f"SVG reference #{name} has no eligible local target."
                )
            targets.append(target)
        size = complexity[element]
        for target in targets:
            size += expansion(target)
            if size > MAX_EXPANSION:
                raise ImageInputError(
                    "svg_limit", "SVG reference expansion exceeds the element limit."
                )
        active.remove(element)
        expanded[element] = size
        return size

    expansion(root)
    return ET.tostring(root, encoding="unicode"), fallback, text


def parse_svg(clean: str) -> tuple[Any, int, int]:
    """Read the SVG viewport and its resolved native elements."""
    try:
        document = SVG.parse(io.BytesIO(clean.encode("utf-8")), reify=True)
        width, height = ceil(float(document.width)), ceil(float(document.height))
    except (ValueError, TypeError, OverflowError, ZeroDivisionError) as exc:
        raise ImageInputError(
            "invalid_svg_geometry", "SVG viewport or elements could not be resolved."
        ) from exc
    if min(width, height) < 1 or width * height > MAX_PIXELS:
        raise ImageInputError("image_pixel_limit", "The SVG canvas exceeds the pixel limit.")
    return document, width, height


def rasterize(clean: str, width: int, height: int) -> bytes:
    """Rasterize preflighted document content with local font and resource lookup disabled."""
    scale = min(4.0, 2048 / max(width, height))
    new_width, new_height = max(1, round(width * scale)), max(1, round(height * scale))
    try:
        return bytes(
            resvg_py.svg_to_bytes(
                svg_string=clean, width=new_width, height=new_height, skip_system_fonts=True
            )
        )
    except (ValueError, TypeError, RuntimeError) as exc:
        raise ImageInputError(
            "svg_render", "The SVG renderer could not rasterize the document."
        ) from exc


def _point(segment: Any, position: float) -> Point2D:
    point = segment.point(position)
    result = (float(point.x), float(point.y))
    if any(not isfinite(value) or abs(value) > 1e9 for value in result):
        raise ImageInputError(
            "svg_limit", "A transformed path has nonfinite or excessive coordinates."
        )
    return result


def _flatten(segment: Any, tolerance: float) -> tuple[Point2D, ...]:
    start, end = _point(segment, 0.0), _point(segment, 1.0)
    points = [start]
    stack = [(0.0, start, 1.0, end, 0)]
    while stack:
        low, a, high, b, depth = stack.pop()
        step = (high - low) / 4
        samples = [_point(segment, low + step * index) for index in (1, 2, 3)]
        arclength = sum(dist(x, y) for x, y in pairwise([a, *samples, b]))
        deviation = max(
            dist(point, (a[0] + (b[0] - a[0]) * index / 4, a[1] + (b[1] - a[1]) * index / 4))
            for index, point in enumerate(samples, start=1)
        )
        if deviation <= tolerance and arclength - dist(a, b) <= tolerance:
            if points[-1] != b:
                points.append(b)
        else:
            if depth >= 16 or len(points) + len(stack) >= MAX_SAMPLES:
                raise ImageInputError("svg_limit", "SVG curve subdivision exceeded its limit.")
            mid = (low + high) / 2
            stack.extend(
                ((mid, samples[1], high, b, depth + 1), (low, a, mid, samples[1], depth + 1))
            )
    return tuple(points)


def native_paths(
    document: Any, tolerance: float
) -> list[tuple[tuple[Point2D, ...], bool, str, bool]]:
    """Extract visible native centerlines, with outlines for filled-only shapes."""
    result = []
    sample_count = 0
    for index, element in enumerate(document.elements()):
        if not isinstance(element, Shape):
            continue
        stroked = bool(element.stroke and element.stroke.value is not None and element.stroke_width)
        filled = bool(element.fill and element.fill.value is not None)
        if not stroked and not filled:
            continue
        if (
            element.values.get("visibility") in {"hidden", "collapse"}
            or element.values.get("display") == "none"
        ):
            continue
        opacity = str(element.values.get("opacity", "1")).strip().removesuffix("%")
        try:
            transparent = bool(opacity) and float(opacity) == 0
        except ValueError as exc:
            raise ImageInputError("invalid_svg_geometry", "SVG opacity must be numeric.") from exc
        if transparent:
            continue
        source_id = element.id or f"element-{index}"
        for subpath_index, subpath in enumerate(Path(element).as_subpaths()):
            points: list[Point2D] = []
            closed = False
            for segment in subpath:
                if isinstance(segment, Move):
                    continue
                closed |= isinstance(segment, Close)
                for point in _flatten(segment, tolerance):
                    if not points or points[-1] != point:
                        points.append(point)
                        sample_count += 1
                        if sample_count > MAX_SAMPLES:
                            raise ImageInputError(
                                "svg_limit", "SVG exceeds the total curve sample budget."
                            )
            if (
                len(points) == 1
                and stroked
                and element.values.get("stroke-linecap") in {"round", "square"}
            ):
                result.append((tuple(points), False, f"{source_id}:{subpath_index}", False))
            if len(points) < 2 or (not stroked and len(points) < 3):
                continue
            closed |= not stroked
            if closed and points[0] != points[-1]:
                points.append(points[0])
            if closed and len(set(points)) < 3:
                closed = False
            result.append((tuple(points), closed, f"{source_id}:{subpath_index}", not stroked))
    return result
