"""Generate 50 original drawings, raster variants, and a versioned topology manifest."""

import argparse
import io
import json
from dataclasses import dataclass
from pathlib import Path

import resvg_py
from PIL import Image


@dataclass(frozen=True)
class Drawing:
    """Original SVG path plus an independently known topology where practical."""

    name: str
    path: str
    topology: tuple[int, int] | None = None
    clean_raster: bool = False
    extra: str = ""


GROUPS = {
    "basic": (
        Drawing("horizontal", "M 8 50 H 92", (1, 0), True),
        Drawing("rising", "M 8 82 L 92 18", (1, 0), True),
        Drawing("bowl", "M 12 35 Q 50 88 88 35", (1, 0), True),
        Drawing("triangle", "M 50 11 L 91 85 H 9 Z", (1, 1), True),
        Drawing("square", "M 13 13 H 87 V 87 H 13 Z", (1, 1), True),
        Drawing("pentagon", "M 50 10 L 89 38 L 75 85 H 25 L 11 38 Z", (1, 1), True),
        Drawing("hexagon", "M 26 10 H 74 L 94 50 L 74 90 H 26 L 6 50 Z", (1, 1), True),
        Drawing("circle", "", (1, 1), True, '<circle cx="50" cy="50" r="40"/>'),
        Drawing("ellipse", "", (1, 1), True, '<ellipse cx="50" cy="50" rx="42" ry="29"/>'),
        Drawing("zigzag", "M 7 68 L 30 24 L 48 67 L 67 26 L 91 67", (1, 0), True),
    ),
    "complex": (
        Drawing("tee", "M 10 20 H 90 M 50 20 V 88", (1, 0), True),
        Drawing("why", "M 16 24 L 50 50 L 84 24 M 50 50 V 91", (1, 0), True),
        Drawing("cross", "M 12 12 L 88 88 M 12 88 L 88 12", (1, 0), True),
        Drawing(
            "figure-eight",
            "M 50 50 L 27 20 L 7 50 L 27 80 Z M 50 50 L 73 20 L 93 50 L 73 80 Z",
            (1, 2),
        ),
        Drawing("parallel", "M 8 50 H 92 M 8 50 Q 50 4 92 50 M 8 50 Q 50 96 92 50", (1, 2)),
        Drawing("six-way", "M 9 50 H 91 M 22 12 L 78 88 M 22 88 L 78 12", (1, 0)),
        Drawing("eight-way", "M 7 50 H 93 M 50 7 V 93 M 15 15 L 85 85 M 15 85 L 85 15", (1, 0)),
        Drawing("overlap", "M 8 50 H 60 M 25 50 H 92", (1, 0), True),
        Drawing("near-touch", "M 7 20 H 46 M 54 20 H 93 M 27 80 H 73", (3, 0), True),
        Drawing("tiny-point", "M 10 35 H 90", (2, 0), False, '<path d="M 50 63 L 50 63"/>'),
        Drawing("adjacent-junctions", "M 9 50 H 91 M 43 19 V 83 M 57 17 V 88", (1, 0)),
        Drawing("small-loop", "M 9 50 H 90 M 50 50 L 44 40 L 50 32 L 56 40 Z", (1, 1)),
        Drawing("grid", "M 15 24 H 85 M 15 76 H 85 M 25 12 V 88 M 75 12 V 88", (1, 1)),
        Drawing("angular-ring-arm", "M 50 12 L 90 50 L 50 88 L 10 50 Z M 50 12 V 4", (1, 1)),
        Drawing(
            "curved-loop-tail",
            "M 48 78 C 8 62 12 16 48 16 C 84 16 91 62 48 78 Z M 48 78 Q 60 90 46 95",
            (1, 1),
        ),
    ),
    "symmetry": (
        Drawing("double-arch", "M 8 76 Q 22 24 48 76 M 52 76 Q 78 24 92 76", (2, 0), True),
        Drawing("nested", "M 8 8 H 92 V 92 H 8 Z M 27 27 H 73 V 73 H 27 Z", (2, 2), True),
        Drawing(
            "double-diamond",
            "M 50 7 L 93 50 L 50 93 L 7 50 Z M 50 25 L 75 50 L 50 75 L 25 50 Z",
            (2, 2),
        ),
        Drawing(
            "star-crossbars",
            "M 50 10 V 90 M 10 50 H 90 M 22 22 L 78 78 M 22 78 L 78 22 M 25 35 H 75",
            None,
        ),
        Drawing("hourglass", "M 12 12 H 88 L 12 88 H 88 Z", (1, 2)),
        Drawing("theta", "M 50 10 A 40 40 0 0 1 50 90 A 40 40 0 0 1 50 10 Z M 10 50 H 90", (1, 2)),
        Drawing(
            "eyes-mouth",
            "M 28 31 a 5 5 0 1 1 0 10 a 5 5 0 1 1 0 -10 Z M 72 31 a 5 5 0 1 1 0 10 a 5 5 0 1 1 0 -10 Z M 24 64 Q 50 88 76 64",
            (3, 2),
            True,
        ),
        Drawing(
            "comb",
            "M 10 72 H 90 M 22 72 V 32 M 36 72 V 23 M 50 72 V 18 M 64 72 V 23 M 78 72 V 32",
            (1, 0),
        ),
        Drawing(
            "mirror-wave",
            "M 8 62 Q 24 18 38 62 T 68 62 T 92 62 M 8 72 Q 24 28 38 72 T 68 72 T 92 72",
            None,
        ),
        Drawing("crown", "M 9 72 L 15 28 L 34 57 L 50 18 L 66 57 L 85 28 L 91 72 Z", (1, 1)),
    ),
    "recognizable": (
        Drawing("mountains", "M 5 82 L 33 30 L 50 60 L 69 18 L 95 82", (1, 0)),
        Drawing(
            "heart",
            "M 50 86 C 42 74 8 53 10 30 C 12 9 38 10 50 31 C 62 10 88 9 90 30 C 92 53 58 74 50 86 Z",
            (1, 1),
        ),
        Drawing(
            "butterfly",
            "M 50 48 C 16 9 8 24 17 50 C 5 72 34 85 50 57 M 50 48 C 84 9 92 24 83 50 C 95 72 66 85 50 57 M 50 82 V 32 L 40 21 M 50 32 L 60 21",
            (1, 2),
        ),
        Drawing("sailboat", "M 10 72 H 90 L 80 87 H 24 Z M 50 72 V 15 L 78 59 H 50", (1, 2)),
        Drawing("tree", "M 50 94 V 70 M 24 70 H 76 L 64 54 H 71 L 50 22 L 29 54 H 36 Z", (1, 1)),
        Drawing(
            "flower",
            "M 50 50 C 22 48 19 18 44 17 Q 51 23 50 50 C 51 20 82 17 83 42 Q 74 53 50 50 C 73 55 84 84 61 86 Q 50 81 50 50 C 49 79 21 85 18 62 Q 25 48 50 50",
            (1, 4),
        ),
        Drawing(
            "umbrella",
            "M 8 52 Q 50 1 92 52 Q 81 43 70 52 Q 60 43 50 52 Q 40 43 30 52 Q 19 43 8 52 M 50 52 V 79 Q 50 91 62 87",
            (1, 1),
        ),
        Drawing("fish", "M 8 50 Q 43 13 75 50 Q 43 87 8 50 Z M 75 50 L 92 27 V 73 Z", (1, 2)),
        Drawing(
            "face",
            "M 91 50 A 41 41 0 1 1 9 50 A 41 41 0 1 1 91 50 Z M 28 40 H 39 M 61 40 H 72 M 32 62 Q 50 81 68 62",
            (4, 1),
        ),
        Drawing(
            "key",
            "M 34 38 A 17 17 0 1 1 34 72 A 17 17 0 1 1 34 38 Z M 51 55 H 91 V 64 H 83 V 71",
            (1, 1),
        ),
    ),
    "difficult": (
        Drawing(
            "dense-crossings",
            "M 9 30 H 91 M 9 45 H 91 M 9 60 H 91 M 9 75 H 91 M 19 12 L 50 91 M 48 12 L 79 91 M 80 12 L 49 91",
            None,
        ),
        Drawing(
            "small-nearby-loops",
            "M 11 50 H 89 M 47 46 h 3 v -3 h -3 Z M 53 54 h 3 v 3 h -3 Z",
            (3, 2),
        ),
        Drawing(
            "tight-lobed-spiral",
            "M 10 78 Q 9 13 60 12 Q 97 12 93 55 Q 90 90 45 89 Q 18 80 23 49 Q 29 20 65 24 Q 85 27 83 55 Q 77 76 58 76 Q 38 76 37 58 Q 38 42 58 40 Q 68 42 66 53",
            (1, 0),
        ),
        Drawing(
            "letter-paths",
            "M 8 76 V 24 H 22 Q 39 25 39 50 Q 39 75 22 76 Z M 49 24 V 62 Q 49 82 68 76 Q 77 73 77 62 V 24 M 85 24 V 76 L 95 59 M 85 49 L 95 34",
            (3, 1),
        ),
        Drawing(
            "clipped-dashes",
            "",
            None,
            False,
            '<defs><clipPath id="cut"><rect x="12" y="18" width="76" height="64"/></clipPath></defs><path clip-path="url(#cut)" d="M 5 50 C 40 5 60 95 95 50" stroke-dasharray="12 4"/>',
        ),
    ),
}

SIZES = (256, 512, 1024, 2048)


def svg(drawing: Drawing) -> str:
    """Serialize a known original fixture into an SVG source."""
    path = f'<path d="{drawing.path}"/>' if drawing.path else ""
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="100" height="100">'
        '<g fill="none" stroke="black" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
        f"{path}{drawing.extra}</g></svg>\n"
    )


def generate(output: Path, *, vector_only: bool = False) -> None:
    """Write original sources, clean 256–2048 raster variants, and the manifest."""
    output.mkdir(parents=True, exist_ok=True)
    entries = []
    for category, designs in GROUPS.items():
        for index, drawing in enumerate(designs):
            source = svg(drawing)
            (output / f"{drawing.name}.svg").write_text(source, encoding="utf-8")
            variants = []
            if not vector_only:
                for size in SIZES:
                    png = bytes(
                        resvg_py.svg_to_bytes(
                            svg_string=source, width=size, height=size, skip_system_fonts=True
                        )
                    )
                    (output / f"{drawing.name}-{size}.png").write_bytes(png)
                    with Image.open(io.BytesIO(png)) as image:
                        white = Image.new("RGBA", image.size, "white")
                        Image.alpha_composite(white, image).convert("RGB").save(
                            output / f"{drawing.name}-{size}.jpg", quality=92, subsampling=0
                        )
                    variants.extend((f"{drawing.name}-{size}.png", f"{drawing.name}-{size}.jpg"))
            entries.append(
                {
                    "id": drawing.name,
                    "category": category,
                    "split": "holdout" if index % 4 == 3 else "calibration",
                    "svg": f"{drawing.name}.svg",
                    "variants": variants,
                    "components": drawing.topology[0] if drawing.topology else None,
                    "cycle_rank": drawing.topology[1] if drawing.topology else None,
                    "clean_raster_topology": drawing.clean_raster,
                }
            )
    assert len(entries) == 50
    manifest = {
        "schema_version": 1,
        "source": "DUBLBond originals",
        "license": "Apache-2.0",
        "designs": entries,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/artifacts/m3/corpus"))
    parser.add_argument("--vector-only", action="store_true")
    args = parser.parse_args()
    generate(args.output, vector_only=args.vector_only)
