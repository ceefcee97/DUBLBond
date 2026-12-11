"""Probe native SVG geometry and bounded local rasterization."""

import argparse
import io
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

import resvg_py
from defusedxml import ElementTree as SafeET
from PIL import Image
from svgelements import SVG, Arc
from svgelements import Path as SvgPath

NS = "{http://www.w3.org/2000/svg}"
MAX_BYTES = 25 * 1024 * 1024
MAX_PIXELS = 25_000_000
ELEMENTS = {"svg", "g", "defs", "path", "rect", "clipPath", "text"}
ATTRIBUTES = {
    "id",
    "viewBox",
    "width",
    "height",
    "x",
    "y",
    "d",
    "transform",
    "fill",
    "stroke",
    "stroke-width",
    "stroke-dasharray",
    "clip-path",
    "font-size",
    "font-family",
}
ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")
INTERNAL_CLIP = re.compile(r"url\(#([A-Za-z][A-Za-z0-9_-]{0,63})\)")
COLOR = re.compile(r"(?:[A-Za-z]{1,32}|#[0-9A-Fa-f]{3,8})")
FAMILY = re.compile(r"[A-Za-z0-9 -]{1,64}")
GEOMETRY = re.compile(r"[0-9eE MmLlHhVvCcSsQqTtAaZz+.,\t\r\n-]+")
TRANSFORM = re.compile(
    r"(?:(?:matrix|translate|scale|rotate|skewX|skewY)\s*\([0-9eE+.,\s-]+\)\s*,?\s*)+"
)
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?")
NATIVE_SOURCE = b"""<svg xmlns="http://www.w3.org/2000/svg" width="120" height="100" viewBox="0 0 120 100">
  <g transform="translate(20 10)"><g transform="scale(2)">
    <path d="M 5 15 A 10 10 0 0 1 25 15" fill="none" stroke="#000" stroke-width="2"/>
  </g></g>
</svg>"""
FALLBACK_SOURCE = b"""<svg xmlns="http://www.w3.org/2000/svg" width="120" height="100"
     viewBox="0 0 120 100">
  <defs><clipPath id="window"><rect width="60" height="100"/></clipPath></defs>
  <path d="M 10 50 L 110 50" clip-path="url(#window)" stroke="#000" stroke-width="6"
        stroke-dasharray="12 8"/>
</svg>"""
FONT_SOURCE = b"""<svg xmlns="http://www.w3.org/2000/svg" width="120" height="60">
  <text x="10" y="42" font-size="36" font-family="Arial">Art</text>
</svg>"""


def preflight(data: bytes, *, width: int, height: int) -> str:
    """Allow only the SVG subset used by this study before passing sanitized XML onward."""
    if len(data) > MAX_BYTES:
        raise ValueError("SVG exceeds input byte limit")
    if min(width, height) < 1 or width * height > MAX_PIXELS:
        raise ValueError("SVG exceeds output pixel limit")
    root = SafeET.fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    if root.tag != NS + "svg":
        raise ValueError("Missing SVG root")

    seen_ids: set[str] = set()
    clips: set[str] = set()
    references: set[str] = set()
    stack = [(root, 0, False)]
    nodes = 0
    numeric_tokens = 0
    while stack:
        element, depth, in_clip = stack.pop()
        nodes += 1
        if nodes > 2_000 or depth > 32:
            raise ValueError("SVG exceeds node or depth limit")
        if not element.tag.startswith(NS) or element.tag.removeprefix(NS) not in ELEMENTS:
            raise ValueError("Unsupported SVG element")
        is_clip = element.tag == NS + "clipPath"
        in_clip = in_clip or is_clip
        for name, value in element.attrib.items():
            if name not in ATTRIBUTES or len(value) > 16_384:
                raise ValueError("Unsupported or oversized SVG attribute")
            if name == "id":
                if not ID.fullmatch(value) or value in seen_ids:
                    raise ValueError("Invalid or duplicate SVG id")
                seen_ids.add(value)
                if is_clip:
                    clips.add(value)
                continue
            if name == "clip-path":
                ref = INTERNAL_CLIP.fullmatch(value)
                if in_clip or ref is None:
                    raise ValueError("Invalid SVG clip reference")
                references.add(ref[1])
                continue
            if name in {"fill", "stroke", "font-family"}:
                pattern = FAMILY if name == "font-family" else COLOR
                if not pattern.fullmatch(value):
                    raise ValueError("Unsupported SVG paint or font")
                continue
            pattern = TRANSFORM if name == "transform" else GEOMETRY
            if not pattern.fullmatch(value):
                raise ValueError("Unsupported SVG geometry syntax")
            values = NUMBER.findall(value)
            numeric_tokens += len(values)
            if numeric_tokens > 20_000 or any(abs(float(number)) > 1e6 for number in values):
                raise ValueError("SVG exceeds geometry limit")
        if len(element.text or "") > 128 or len(element.tail or "") > 128:
            raise ValueError("SVG exceeds text limit")
        stack.extend((child, depth + 1, in_clip) for child in element)

    if not references <= clips:
        raise ValueError("Missing SVG clip target")
    return ET.tostring(root, encoding="unicode")


def rasterize(data: bytes, *, width: int, height: int, font: Path | None = None) -> bytes:
    clean = preflight(data, width=width, height=height)
    return bytes(
        resvg_py.svg_to_bytes(
            svg_string=clean,
            width=width,
            height=height,
            skip_system_fonts=True,
            font_files=[str(font)] if font is not None else None,
        )
    )


def alpha(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as image:
        assert image.mode == "RGBA"
        return image.getchannel("A")


def run(output_dir: Path, *, font: Path | None = None) -> dict[str, object]:
    """Compare one native path with raster ink and exercise the fallback renderer."""
    output_dir.mkdir(parents=True, exist_ok=True)
    normalized = preflight(NATIVE_SOURCE, width=120, height=100)
    svg = SVG.parse(io.BytesIO(normalized.encode("utf-8")))
    (path,) = [item for item in svg.elements() if isinstance(item, SvgPath)]
    (arc,) = [segment for segment in path if isinstance(segment, Arc)]
    assert complex(arc.start) == complex(30, 40)
    midpoint = arc.point(0.5)
    assert abs(complex(midpoint.x, midpoint.y) - complex(50, 20)) < 1e-8
    assert complex(arc.end) == complex(70, 40)
    assert path.stroke_width == 4

    native = rasterize(NATIVE_SOURCE, width=120, height=100)
    fallback = rasterize(FALLBACK_SOURCE, width=120, height=100)
    native_mask = alpha(native)
    fallback_mask = alpha(fallback)
    assert native_mask.size == (120, 100)
    assert native_mask.getpixel((50, 20)) == 255 and native_mask.getpixel((0, 0)) == 0
    assert fallback_mask.getpixel((15, 50)) == 255
    assert fallback_mask.getpixel((25, 50)) == fallback_mask.getpixel((70, 50)) == 0
    (output_dir / "nested-arc.svg").write_bytes(NATIVE_SOURCE)
    (output_dir / "nested-arc.png").write_bytes(native)
    (output_dir / "clipped-dash.svg").write_bytes(FALLBACK_SOURCE)
    (output_dir / "clipped-dash.png").write_bytes(fallback)

    no_font = rasterize(FONT_SOURCE, width=120, height=60)
    assert alpha(no_font).getbbox() is None
    font_bounds = None
    if font is not None:
        font_png = rasterize(FONT_SOURCE, width=120, height=60, font=font)
        font_bounds = alpha(font_png).getbbox()
        assert font_bounds is not None
        (output_dir / "configured-font.png").write_bytes(font_png)
    report = {
        "resvg_py": resvg_py.__version__,
        "native_bounds": native_mask.getbbox(),
        "fallback_bounds": fallback_mask.getbbox(),
        "text_without_font": "transparent",
        "explicit_font": font.name if font is not None else None,
        "explicit_font_bounds": font_bounds,
    }
    (output_dir / "svg.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/artifacts/m0/svg"))
    parser.add_argument("--font", type=Path)
    args = parser.parse_args()
    run(args.output, font=args.font)
