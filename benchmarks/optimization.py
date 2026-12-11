"""Measure M6 effort modes against the fixed M4 direct baseline."""

import argparse
import ctypes
import json
import platform
import statistics
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from dublbond import Config, generate, load_config
from dublbond.budget import Budget, Effort
from dublbond.generation import GenerationInfeasible, generate_outline
from dublbond.graph_builder import build_geometry_graph
from dublbond.libraries import PALETTES
from dublbond.preprocessing import preprocess_image
from dublbond.preprocessing.models import ImageInputError
from dublbond.scoring import score_candidate
from dublbond.search import SearchSummary, optimize_candidates


def peak_rss() -> int:
    """Return this process's measured peak working set in bytes."""
    if sys.platform != "win32":
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value * 1024)

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.c_uint32),
            ("PageFaultCount", ctypes.c_uint32),
            *(
                (name, ctypes.c_size_t)
                for name in (
                    "PeakWorkingSetSize",
                    "WorkingSetSize",
                    "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage",
                    "PagefileUsage",
                    "PeakPagefileUsage",
                )
            ),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    handles = ctypes.WinDLL("kernel32", use_last_error=True)
    handles.GetCurrentProcess.restype = ctypes.c_void_p
    get_info = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    get_info.argtypes = (ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_uint32)
    if not get_info(handles.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(counters.PeakWorkingSetSize)


def result_data(result: SearchSummary, started: float) -> dict[str, object]:
    """Preserve score reports, counts and actual work for each algorithm."""
    scores = [
        {
            "smiles": item.candidate.molecule.report.canonical_smiles,
            "heavy_atoms": item.candidate.molecule.report.heavy_atoms,
            "score": item.score.model_dump(mode="json"),
        }
        for item in result.candidates
    ]
    return {
        "seconds": perf_counter() - started,
        "peak_rss_bytes": peak_rss(),
        "termination": result.termination,
        "discrete_evaluations": result.discrete_evaluations,
        "coordinate_evaluations": result.coordinate_evaluations,
        "best_raw": max((item.score.total for item in result.candidates), default=None),
        "distinct_identities": len({item["smiles"] for item in scores}),
        "valid_count": len(scores),
        "results": scores,
    }


def run(corpus: Path, output: Path, *, complete: bool = False) -> None:
    """Run fixed-seed baseline, refinement, greedy, beam, and hybrid/beam on both splits."""
    manifest = json.loads((corpus / "manifest.json").read_text())
    selected = [
        item
        for item in manifest["designs"]
        if item["components"] is not None and item["split"] == "holdout"
    ]
    selected += [
        item
        for item in manifest["designs"]
        if item["id"] in {"horizontal", "why", "heart", "six-way"}
    ]
    if complete:
        selected = manifest["designs"]
    config = load_config(
        "generation: {mode: outline, palette: hydrocarbon, num_candidates: 4}\n"
        "optimization: {effort: quick, evaluation_budget: 24, iterations: 4, coordinate_budget: 6}"
    )
    palette = PALETTES["hydrocarbon"]
    rows = []
    failures = []
    for item in selected:
        source = corpus / item["svg"]
        started = perf_counter()
        try:
            geometry = build_geometry_graph(preprocess_image(source))
            baseline = generate_outline(geometry, seed=42)
        except (ImageInputError, GenerationInfeasible) as exc:
            failures.append({"id": item["id"], "split": item["split"], "error": str(exc)})
            continue
        raw = score_candidate(baseline)
        measures = {
            "direct": {
                "best_raw": raw.total,
                "score": raw.model_dump(mode="json"),
                "seconds": perf_counter() - started,
                "peak_rss_bytes": peak_rss(),
            }
        }
        for method in ("coordinate_only", "greedy", "beam", "hybrid_beam"):
            started = perf_counter()
            settings = config.optimization.model_copy(
                update={"method": "greedy" if method == "greedy" else "beam"}
            )
            variant: Config = config.model_copy(update={"optimization": settings})
            pool = (baseline,)
            budget = None
            if method == "coordinate_only":
                budget = Budget(Effort(1, 1, 0, 3))
            elif method == "hybrid_beam":
                hybrid = variant.generation.model_copy(update={"mode": "hybrid"})
                variant = variant.model_copy(update={"generation": hybrid})
                hybrid_result = generate(source, config=variant)
                if hybrid_result.search is None:
                    raise RuntimeError("Expected hybrid search evidence.")
                measures[method] = result_data(hybrid_result.search, started)
                continue
            measures[method] = result_data(
                optimize_candidates(pool, variant, palette, budget=budget), started
            )
        for name, values in measures.items():
            print(f"{item['id']:24} {name:16} {values['best_raw']}", flush=True)
        rows.append({"id": item["id"], "split": item["split"], "measures": measures})
    improvements = {
        method: statistics.median(
            row["measures"][method]["best_raw"] - row["measures"]["direct"]["best_raw"]
            for row in rows
            if row["split"] == "holdout" and row["measures"][method]["best_raw"] is not None
        )
        for method in ("coordinate_only", "greedy", "beam", "hybrid_beam")
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1,
        "manifest_version": manifest["schema_version"],
        "metric_version": 1,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "rdkit": version("rdkit"),
        "config": config.model_dump(mode="json"),
        "holdout_median_improvement": improvements,
        "cases": rows,
        "direct_failures": failures,
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print("Holdout median improvement:", improvements)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=Path("benchmarks/artifacts/m3/corpus"))
    parser.add_argument(
        "--output", type=Path, default=Path("benchmarks/artifacts/m6/comparison.json")
    )
    parser.add_argument("--complete", action="store_true", help="Compare all original SVGs.")
    args = parser.parse_args()
    run(args.corpus, args.output, complete=args.complete)
