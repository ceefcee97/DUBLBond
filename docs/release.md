# Release verification

## Local prerelease

DUBLBond 1.0.0rc1 is a local prerelease. Build from the lockfiles by following the [development guide](development.md). The wheel carries its compiled GUI assets, development-free runtime dependencies, and required notices. The source archive carries the same compiled bundle so it can produce a wheel with Python build tooling.

## Reproducible checks

```sh
python -m benchmarks.release_matrix --cohort vector --output benchmarks/artifacts/m10/vector-matrix.json
python -m benchmarks.release_matrix --cohort raster --output benchmarks/artifacts/m10/raster-matrix.json
python -m benchmarks.optimization --complete --output benchmarks/artifacts/m10/strategy-comparison.json
python -m benchmarks.release_examples --output benchmarks/artifacts/m10/examples
python -I scripts/verify_wheel.py
python -I scripts/verify_wheel.py --gui
```

Run the last two commands with Python from the corresponding fresh wheel installations. The GUI smoke uses the loopback server with a Python-only PATH. Chromium tests separately exercise the offline user workflows with external routes blocked. Peak RSS is the high-water mark for each benchmark process. Timings and search scores describe the reported environment and configuration.

## Windows benchmark results

The corpus contains 50 original drawings and eight raster variants per drawing. With seed 42, two requested candidates, and a 12-trial hybrid budget, all 450 files yielded candidates. All 900 candidates passed independent sanitization, palette, atom-budget, and SMILES readback checks. Benchmarks ran on Windows x64, CPython 3.13.5, and RDKit 2026.9.3.

| Input cohort | Generated | Median elapsed | Maximum elapsed | Process peak RSS |
| --- | ---: | ---: | ---: | ---: |
| Original SVG | 50/50 | 1.02 s | 1.95 s | 162.7 MiB |
| Raster variants | 400/400 | 1.08 s | 2.11 s | 220.7 MiB |

All 46 SVGs with known topology and all 72 preregistered clean raster cases matched. Across all raster variants with known topology, 350 of 368 matched. The per-image reports retain the differing topologies and all diagnostics.

Across all 50 originals, the median scores on the 10 held-out drawings improved by 5.38 points for coordinate refinement, 5.52 for greedy search, 5.52 for beam search, and 5.38 for hybrid/beam compared with the direct baseline. Hybrid/beam scored 1.01 points below the baseline on the parallel-path drawing. The reports retain each score component, distinct canonical identities, timing, trial counts, and termination.

The default Quick run took 5.56 seconds on the horizontal line. The default Standard and Thorough runs took 18.87 and 43.21 seconds on the butterfly. Each produced 20 candidates. The timings met the provisional targets for these samples. Human aesthetic calibration remains pending owner review. Inspect the actual rendered comparisons in the examples output.

## Known limitations

High-resolution or irregular raster drawings can be more expensive to trace. Small gaps or crowded strokes can produce different topology from the original, even when a valid molecule is returned. Review the source overlay and prepare-stage graph before exporting an important drawing. Scores compare shape, depiction, and configured constraints. Artistically distorted coordinates may require a conventional export to preserve a structure's specified stereochemistry.

## Owner release checklist

- [ ] Run and review the configured Windows x64, Linux x64, and Apple Silicon macOS matrix on both supported Python versions. Save actual CI results.
- [ ] Review visual examples, benchmark regressions, and any provisional quality or timing targets that were missed.
- [ ] Verify the package name, relevant trademark and employer/IP obligations, and permission to distribute all project assets. The PyPI metadata endpoint returned HTTP 404 for `dublbond` during the local check.
- [ ] Verify SHA-256 digests and build provenance for the files selected for release.
- [ ] Approve the intended GitHub repository and PyPI project ownership, release text, version, and any TestPyPI rehearsal.
- [ ] Explicitly authorize any tag, push, upload, and public release. Configure trusted publishing only after the owner chooses the repository and package.
