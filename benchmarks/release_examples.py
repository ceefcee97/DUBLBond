"""Measure default search presets and save aligned examples for visual review."""

import argparse
import json
import platform
from io import BytesIO
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageDraw

from benchmarks.optimization import peak_rss
from dublbond import export_artwork, export_molecule, generate, load_config
from dublbond.budget import resolve_effort
from dublbond.generation import generate_outline
from dublbond.output import artwork_bytes
from dublbond.preprocessing.svg import parse_svg, preflight, rasterize


def run(corpus: Path, destination: Path) -> None:
    """Record measured defaults on a simple and moderate input and save comparable artwork."""
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    selections = (
        ("horizontal", "quick", 10),
        ("butterfly", "standard", 60),
        ("butterfly", "thorough", 300),
    )
    for name, effort, target in selections:
        path = corpus / f"{name}.svg"
        config = load_config(f"optimization: {{effort: {effort}}}")
        started = perf_counter()
        result = generate(path, config=config)
        duration = perf_counter() - started
        best = result.best_candidate
        assert best is not None and result.search is not None
        settings = resolve_effort(config.optimization)
        records.append(
            {
                "source": path.name,
                "effort": effort,
                "seed": config.generation.random_seed,
                "candidates": len(result.candidates),
                "score": result.search.candidates[0].score.model_dump(mode="json"),
                "duration_seconds": duration,
                "target_seconds": target,
                "met_target": duration < target,
                "evaluation_limit": settings.evaluations,
                "discrete_evaluations": result.search.discrete_evaluations,
                "coordinate_evaluations": result.search.coordinate_evaluations,
                "termination": result.search.termination,
                "process_peak_rss_bytes": peak_rss(),
            }
        )
        prefix = destination / f"{name}-{effort}"
        export_artwork(best, prefix.with_suffix(".svg"))
        export_molecule(best, prefix.with_suffix(".smi"))
        export_molecule(best, prefix.with_suffix(".mol"), layout="conventional")

        sanitized, _, _ = preflight(path.read_bytes())
        _, width, height = parse_svg(sanitized)
        baseline = generate_outline(result.geometry, seed=config.generation.random_seed)
        sources = (
            ("Original drawing", rasterize(sanitized, width, height)),
            ("Direct outline", artwork_bytes(baseline, "png", dimensions=(480, 480))),
            (f"Hybrid with {effort} effort", artwork_bytes(best, "png", dimensions=(480, 480))),
        )
        panels = Image.new("RGB", (1504, 520), "white")
        labels = ImageDraw.Draw(panels)
        for index, (title, content) in enumerate(sources):
            x = 16 + index * 496
            labels.text((x, 8), title, fill="#243329", font_size=17)
            with Image.open(BytesIO(content)) as picture:
                picture = picture.convert("RGBA")
                if index == 0:
                    picture = picture.resize((424, 424), Image.Resampling.LANCZOS)
                panels.paste(
                    picture,
                    (x + (480 - picture.width) // 2, 32 + (480 - picture.height) // 2),
                    picture,
                )
        panels.save(prefix.with_name(prefix.name + "-comparison.png"))
        print(f"{name} {effort}: {duration:.2f}s ({result.search.termination})", flush=True)
    report = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "reference": records,
    }
    (destination / "presets.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=Path("benchmarks/artifacts/m3/corpus"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.corpus, args.output)
