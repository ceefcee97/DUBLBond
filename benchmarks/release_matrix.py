"""Generate and verify candidates for every original and raster variant in corpus v1."""

import argparse
import json
import platform
import statistics
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Any

from rdkit import Chem

from benchmarks.optimization import peak_rss
from dublbond import generate, load_config
from dublbond.output import molecule_bytes

CONFIG = """
generation: {mode: hybrid, palette: mixed_organic, num_candidates: 2, random_seed: 42}
optimization: {effort: quick, evaluation_budget: 12, coordinate_budget: 2, iterations: 2}
"""


def measure(path: Path, design: dict[str, Any]) -> dict[str, Any]:
    """Run the real engine and independently check both sanitization and exported identity."""
    options = load_config(CONFIG)
    started = perf_counter()
    record: dict[str, Any] = {
        "design": design["id"],
        "file": path.name,
        "category": design["category"],
        "split": design["split"],
        "source_format": path.suffix.lstrip("."),
        "expected_topology": [design["components"], design["cycle_rank"]]
        if design["components"] is not None
        else None,
    }
    try:
        generated = generate(path, config=options)
    except (ValueError, OSError) as exc:
        record.update(status="rejected", candidates=[], error=str(exc))
    else:
        search = generated.search
        record.update(
            status=generated.status,
            seconds=perf_counter() - started,
            termination=search.termination if search else None,
            discrete_evaluations=search.discrete_evaluations if search else None,
            coordinate_evaluations=search.coordinate_evaluations if search else None,
            observed_topology=[generated.geometry.components, generated.geometry.cycle_rank],
            diagnostics=[message.model_dump(mode="json") for message in generated.diagnostics],
            candidates=[],
        )
        for index, candidate in enumerate(generated.candidates):
            built = candidate.molecule
            smiles = built.report.canonical_smiles
            mol = built.as_rdkit()
            sanitized = Chem.SanitizeMol(mol, catchErrors=True) == Chem.SanitizeFlags.SANITIZE_NONE
            exported = molecule_bytes(candidate, "smiles").decode("utf-8").strip()
            score = search.candidates[index].score if search else None
            record["candidates"].append(
                {
                    "smiles": smiles,
                    "heavy_atoms": mol.GetNumHeavyAtoms(),
                    "rdkit_sanitized": sanitized and built.report.valid,
                    "within_atom_budget": mol.GetNumHeavyAtoms()
                    <= options.generation.max_heavy_atoms,
                    "within_palette": (
                        all(
                            atom.GetSymbol() in generated.palette_snapshot.policy.allowed_elements
                            for atom in mol.GetAtoms()
                        )
                        and (
                            generated.palette_snapshot.policy.net_charge is None
                            or Chem.GetFormalCharge(mol)
                            == generated.palette_snapshot.policy.net_charge
                        )
                        and (
                            generated.palette_snapshot.policy.allow_radicals
                            or not any(atom.GetNumRadicalElectrons() for atom in mol.GetAtoms())
                        )
                    )
                    if generated.palette_snapshot
                    else False,
                    "smiles_identity": exported == smiles,
                    "fragment_ids": candidate.fragment_ids,
                    "score": score.model_dump(mode="json") if score else None,
                }
            )
    record.setdefault("seconds", perf_counter() - started)
    record["process_peak_rss_bytes"] = peak_rss()
    return record


def run(corpus: Path, output: Path, cohort: str) -> None:
    """Write per-input evidence and cumulative results for the requested manifest cohort."""
    manifest = json.loads((corpus / "manifest.json").read_text(encoding="utf-8"))
    rows = []
    for design in manifest["designs"]:
        files = ([] if cohort == "raster" else [design["svg"]]) + (
            [] if cohort == "vector" else design["variants"]
        )
        for filename in files:
            rows.append(measure(corpus / filename, design))
        print(f"{cohort:6} {design['id']:24} {len(rows):3} inputs measured", flush=True)

    candidates = [item for row in rows for item in row["candidates"]]
    success = sum(bool(row["candidates"]) for row in rows)
    failures = [
        item["smiles"]
        for item in candidates
        if not all(
            item[key]
            for key in (
                "rdkit_sanitized",
                "within_atom_budget",
                "within_palette",
                "smiles_identity",
            )
        )
    ]
    output.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "inputs": len(rows),
        "inputs_with_candidates": success,
        "candidates": len(candidates),
        "invalid_candidates": failures,
        "median_seconds": statistics.median(row["seconds"] for row in rows),
        "max_seconds": max(row["seconds"] for row in rows),
        "peak_rss_bytes": peak_rss(),
        "termination": dict(Counter(row.get("termination", row["status"]) for row in rows)),
    }
    report = {
        "schema_version": 1,
        "manifest_version": manifest["schema_version"],
        "cohort": cohort,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor(),
        "packages": {
            name: version(name)
            for name in ("dublbond", "rdkit", "numpy", "scikit-image", "resvg-py")
        },
        "config": load_config(CONFIG).model_dump(mode="json"),
        "summary": summary,
        "cases": rows,
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if failures:
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=Path("benchmarks/artifacts/m3/corpus"))
    parser.add_argument("--cohort", choices=("all", "vector", "raster"), default="all")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.corpus, args.output, args.cohort)
