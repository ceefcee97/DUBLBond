"""Measure canonical SVG and clean raster topology against the fixture manifest."""

import argparse
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from scipy.sparse.csgraph import connected_components

from dublbond.config import PreprocessingSettings
from dublbond.geometry_debug import write_geometry_debug
from dublbond.graph_builder import build_geometry_graph
from dublbond.preprocessing import preprocess_image
from dublbond.preprocessing.models import ImageInputError
from dublbond.preprocessing.raster import clean_mask, decode, threshold_image, trace_raster


def measure(
    source: Path, expected: tuple[int, int], *, debug: Path | None = None
) -> dict[str, object]:
    """Run the public source pipeline and record measured topology."""
    start = perf_counter()
    try:
        graph = build_geometry_graph(preprocess_image(source, debug_directory=debug))
    except (ImageInputError, ValueError) as exc:
        return {
            "file": source.name,
            "expected": expected,
            "observed": None,
            "passed": False,
            "error": str(exc),
            "seconds": perf_counter() - start,
        }
    observed = graph.components, graph.cycle_rank
    if debug is not None:
        write_geometry_debug(graph, debug)
    return {
        "file": source.name,
        "expected": expected,
        "observed": observed,
        "passed": observed == expected,
        "seconds": perf_counter() - start,
    }


def skan_topology(source: Path) -> tuple[int, int]:
    """Measure Skan on the same decoded raster and thinned pixel mask."""
    from skan.csr import skeleton_to_csgraph

    settings = PreprocessingSettings()
    gray = decode(source.read_bytes(), "PNG" if source.suffix == ".png" else "JPEG")
    mask, _ = clean_mask(gray, threshold_image(gray, settings), settings)
    _, skeleton, _ = trace_raster(mask, settings)
    assert skeleton is not None
    adjacency, _ = skeleton_to_csgraph(skeleton)
    vertices = adjacency.shape[0]
    components = connected_components(adjacency, directed=False, return_labels=False)
    return int(components), int(adjacency.nnz // 2 - vertices + components)


def report(corpus: Path, output: Path, *, compare_skan: bool = False) -> None:
    """Run predeclared vector and clean raster cohorts and save per-file evidence."""
    declared = json.loads((corpus / "manifest.json").read_text(encoding="utf-8"))
    vectors, rasters = [], []
    output.mkdir(parents=True, exist_ok=True)
    for design in declared["designs"]:
        if design["components"] is None:
            continue
        expected = (design["components"], design["cycle_rank"])
        vectors.append(measure(corpus / design["svg"], expected))
        if design["clean_raster_topology"]:
            for variant in design["variants"]:
                if not variant.endswith(("-256.png", "-256.jpg", "-512.png", "-512.jpg")):
                    continue
                debug = output / "debug-cross" if variant == "cross-512.png" else None
                measured = measure(corpus / variant, expected, debug=debug)
                if compare_skan:
                    try:
                        measured["skan_observed"] = skan_topology(corpus / variant)
                        measured["skan_passed"] = measured["skan_observed"] == expected
                    except (ValueError, IndexError, RuntimeError) as exc:
                        measured["skan_passed"] = False
                        measured["skan_error"] = str(exc)
                rasters.append(measured)
    facts = {
        "schema_version": 1,
        "manifest_version": declared["schema_version"],
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "versions": {
            name: version(name)
            for name in ("numpy", "scipy", "scikit-image", "shapely", "resvg-py")
        },
        "svg": vectors,
        "clean_raster": rasters,
        "vector_passed": sum(bool(row["passed"]) for row in vectors),
        "clean_raster_passed": sum(bool(row["passed"]) for row in rasters),
    }
    if compare_skan:
        facts["skan_version"] = version("skan")
        facts["skan_passed"] = sum(bool(row["skan_passed"]) for row in rasters)
    (output / "topology.json").write_text(json.dumps(facts, indent=2) + "\n", encoding="utf-8")
    print(f"SVG {facts['vector_passed']}/{len(vectors)}")
    print(f"Raster {facts['clean_raster_passed']}/{len(rasters)}")
    if compare_skan:
        print(f"Skan {facts['skan_passed']}/{len(rasters)}")
    for row in (*vectors, *rasters):
        if not row["passed"]:
            print(
                f"{row['file']} expected {row['expected']}, observed {row['observed']}",
                row.get("error", ""),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=Path("benchmarks/artifacts/m3/corpus"))
    parser.add_argument("--output", type=Path, default=Path("benchmarks/artifacts/m3"))
    parser.add_argument("--compare-skan", action="store_true")
    args = parser.parse_args()
    report(args.corpus, args.output, compare_skan=args.compare_skan)
