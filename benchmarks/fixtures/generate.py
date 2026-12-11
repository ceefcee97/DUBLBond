"""Generate the first deterministic topology fixtures and a versioned manifest."""

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Design:
    """An original line design with a known topology."""

    fixture_id: str
    path: str
    components: int
    cycle_rank: int
    max_degree: int
    split: str = "calibration"


DESIGNS = (
    Design("line", "M 12 50 L 88 50", 1, 0, 1),
    Design("triangle", "M 50 15 L 85 80 L 15 80 Z", 1, 1, 2),
    Design("three-way", "M 50 50 L 12 20 M 50 50 L 88 20 M 50 50 L 50 88", 1, 0, 3),
    Design("cross", "M 15 15 L 85 85 M 15 85 L 85 15", 1, 0, 4, "holdout"),
    Design("near-touch", "M 10 50 L 48 50 M 52 50 L 90 50", 2, 0, 1, "holdout"),
)


def generate(output: Path) -> None:
    """Write canonical SVG files and a matching manifest."""
    output.mkdir(parents=True, exist_ok=True)
    designs = []
    for design in DESIGNS:
        filename = f"{design.fixture_id}.svg"
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" '
            'viewBox="0 0 100 100">\n'
            f'  <path d="{design.path}" fill="none" stroke="#000" stroke-width="2"/>\n'
            "</svg>\n"
        )
        (output / filename).write_text(svg, encoding="utf-8")
        fields = asdict(design)
        del fields["path"]
        designs.append({**fields, "svg": filename})
    manifest = {
        "schema_version": 1,
        "source": "DUBLBond original",
        "license": "Apache-2.0",
        "designs": designs,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/artifacts/m0/fixtures"))
    generate(parser.parse_args().output)
