# DUBLBond — Implementation status

**Planning:** complete (nine confirmed phases; specification prepared).

**Development:** M0 through M9 verified locally.

**Current milestone:** M10.

**Target:** v1.0.0 release candidate, owner-gated publication.

This tracker records executed verification and open gates. Read `PLAN.md` for full requirements/gates and `AGENTS.md` for working rules.

## Milestone summary

| Milestone | Deliverable | Status | Gate evidence / commit |
|---|---|---|---|
| M0 | Repository, environment, critical feasibility spikes | Verified | Windows gates and six wheel-resolution checks passed. Local commit: 3c46b87. |
| M1 | Models, molecule builder and hard validation | Verified | 47 tests on each Windows interpreter. Local commit: 577078d. |
| M2 | Direct generation on geometric fixtures | Verified | 11/11 manual fixtures, 64 tests per Windows Python. Local commit: dc6a5a7. |
| M3 | SVG/raster preprocessing and graph construction | Verified | 46/46 known SVG topologies, 72/72 clean raster cases. Local commit: ada06ad. |
| M4 | First end-to-end converter and real examples | Verified | 18/18 supported example runs, fresh offline wheel smoke. Local commit: 48619e5. |
| M5 | Fragments, palettes and hybrid/scaffold modes | Verified | 42 curated templates, four palettes, and three seeded strategies. Local commit: 4a1e152. |
| M6 | Metrics, optimization and candidate ranking | Verified | 124 tests per interpreter and positive held-out median. Local commit: e7f56e1. |
| M7 | Full rendering and exports | Verified | Seven formats, 130 tests per Windows Python. Local commit: 0e62a57. |
| M8 | API, CLI, projects and libraries | Verified | 141 tests per Windows Python and fresh offline core wheel. Local commit: 5c7481b. |
| M9 | Offline GUI and graphical fragment editor | Verified locally | 142 Python tests per Windows interpreter, four installed-wheel workflows and real graphical fragment generation. Local commit: 5c629d5. |
| M10 | Cross-platform integration and release candidate | Local candidate built; release gate pending | 1.0.0rc1, 143 tests per Windows interpreter, 450/450 corpus inputs. Native Linux, Apple Silicon, and owner approval remain pending. |

## Task checklist

### M0 — Repository and feasibility
- [x] Inspect existing repository, Git state and available tools.
- [x] Initialize package metadata, dependencies/lockfiles, license, docs skeleton, CI matrix and quality tools.
- [x] Verify Python/platform wheel matrix; record actual versions.
- [x] RDKit builder/ports/coordinates/H/stereo/export feasibility spike.
- [x] Safe SVG and rasterizer/font/limits feasibility spike.
- [x] Ketcher standalone offline draw/export/stable port mapping spike.
- [x] Establish initial fixture generator and schema/ADR decisions.
- [x] Execute milestone gate, record evidence and local commit.

### M1 — Scientific foundation
- [x] Versioned config and typed models, coordinate transforms and stable IDs.
- [x] RDKit builder, hard validity, identity/stereo/charge/radical/palette constraints.
- [x] Structured diagnostics, serialization and deterministic seeds.
- [x] Positive, negative and property tests; gate and commit.

### M2 — Direct generation
- [x] Manual geometric fixture builders and landmark-aware atom budget/placement.
- [x] Paths, loops, parallel edges, high-degree junction expansion and isolated features.
- [x] Connectivity modes and source provenance.
- [x] Real molecular examples; gate and commit.

### M3 — Image ingestion and graph
- [x] Safe SVG native/fallback and raster PNG/JPEG centerline/contour.
- [x] Threshold/cleanup/gap repair, skeleton traversal comparison, normalized paths.
- [x] Multigraph intersections/alternatives, cycles/regions, topology-safe simplification.
- [x] Symmetry, importance overrides, candidate bridges, debug files.
- [x] ~50 original benchmark designs and raster variants, topology/security tests; gate and commit.

### M4 — Working baseline
- [x] End-to-end image→valid molecule, basic Python and CLI generation.
- [x] SVG/PNG/SMILES/MOL/JSON real samples and visual review artifacts.
- [x] Baseline measurements and known limitations; gate and commit.

### M5 — Fragment and hybrid engine
- [x] Curated library, custom templates, validated port assembly and alignment.
- [x] Linear linkers, ring/fused/junction choices, component bridges.
- [x] Outline/scaffold/hybrid, four builtin palettes, custom rules.
- [x] Multiple seeded candidates, informational plausibility; gate and commit.

### M6 — Optimization
- [x] Standardized visual metrics and depiction/topology/symmetry scores.
- [x] Ranking, connectivity window, diversity and complexity tie policy.
- [x] Anchored coordinate refinement, validated edit operators, greedy/beam.
- [x] Presets, budget/cancellation, benchmark calibration and holdout results; gate and commit.

### M7 — Rendering and exports
- [x] Art/conventional layouts, skeletal/condensed/expanded H, aromatic styles.
- [x] Styling, interactive IDs, overlays/error maps, PNG print/DPI.
- [x] All seven formats, V3000/V2000, identity/stereo/coordinate round-trip and batch export.
- [x] Rendering/export regressions and real artifacts; gate and commit.

### M8 — API, CLI and projects
- [x] Public API and full CLI commands, config parity and batch/error behavior.
- [x] Versioned secure project archives, history/favorites, snapshots/recovery and local libraries.
- [x] Caching/invalidation, docs examples and core wheel smoke; gate and commit.

### M9 — Offline graphical application
- [x] FastAPI security/routes, worker jobs/cancellation and partial results.
- [x] React create/prepare/generate/gallery/viewer/export workflows.
- [x] Ketcher full fragment editor and working port adapter, custom palette editor.
- [x] Project history/recovery, examples, bundled assets and complete offline E2E.
- [x] Fresh installed GUI wheel, security/accessibility checks; gate and commit.

### M10 — Integration and release candidate
- [ ] Full core/frontend/GUI/security tests and cross-platform/Python matrix.
- [x] Full benchmark report, real examples, runtime/RSS and limitations.
- [x] Wheel and source archive, fresh Windows core/GUI pip installs and offline tests on both Python versions.
- [x] Full documentation, license notices, dependency audits and release notes.
- [ ] Owner name/IP/publication checks and release approval checklist (no automatic publishing).
- [ ] Verify final gate, build release candidate and local commit; document any pending owner/CI decisions.

## Current task

The local release candidate is in dist/. The release gate requires actual Linux and Apple Silicon runs and owner review of the release checklist, including name and IP obligations.

## Verification log (append actual results)

| Date | Milestone/task | Command / environment | Result | Artifact / commit |
|---|---|---|---|---|
| 2026-12-10 | M0 environment and wheel matrix | Windows x64 build 26300, Git 2.56.0, uv 0.12.13, CPython 3.12.14 and 3.13.5, Node 24.22.3, npm 11.17.0. `uv lock --check`; `uv export --locked --all-extras --no-emit-project --no-hashes` then `uv pip install --dry-run --only-binary :all: --python-platform TARGET --python-version VERSION` | Binary resolution succeeded for Windows x64, Linux x64 manylinux 2.28 and Apple Silicon, each with Python 3.12 and 3.13. Native Windows tests ran. Native Linux and macOS CI are pending. | `uv.lock`, `.github/workflows/ci.yml` |
| 2026-12-10 | M0 Python tests and docs | `python -m pytest` on both Windows interpreters; `uv run --locked --no-sync ruff check .`; `uv run --locked --no-sync ruff format --check .`; `uv run --locked --no-sync mypy src/dublbond`; `uv run --locked --no-sync mkdocs build --strict` | 15 tests passed on each interpreter. Lint, formatting, typing and docs passed. | `tests/`, `site/` |
| 2026-12-10 | M0 RDKit and raster | `python -m benchmarks.spikes.chemistry`; `python -m benchmarks.spikes.svg --font C:\Windows\Fonts\arial.ttf`; `python -m benchmarks.fixtures.generate` | RDKit 2026.09.3 and resvg-py 0.5.0 emitted real output. Two unsafe artistic MOL serializations changed the specified E/Z identity and were withheld. Both matching safe alternatives and SVG fallback/alpha/font evidence are saved. Five original fixtures produced reproducible manifest and SVG bytes. | `benchmarks/artifacts/m0/`, ADR 0002 |
| 2026-12-10 | M0 frontend | `npm ci --ignore-scripts --no-audit --no-fund`; `npm run typecheck`; `npm run lint`; `npm run test`; `npm run build`; `npm run test:e2e` against the built preview | Three Vitest tests and two real Chromium tests passed. Canvas draw/edit, port mapping after reordering, stereo export/import, and loopback-only workflow verified. Vite reports a large embedded-WASM chunk. | `frontend/test-results/`, `frontend/dist/`, ADR 0001 |
| 2026-12-10 | M0 distribution | `uv build --no-sources`; fresh `python -m pip install --only-binary=:all:` and isolated import for core and GUI-extra wheels under both supported Windows Python versions | Source and wheel built and inspected. Four Windows installs passed. The GUI extra smoke covered dependency and import separation. M9 owns the installed GUI application. License inventory captured 76 Python packages and 495 npm lock entries. | `dist/`, `benchmarks/artifacts/m0/dependency-licenses.json` |

| 2026-12-10 | M1 scientific foundation | `uv run --locked --no-sync pytest` and `mypy src/dublbond` on Windows CPython 3.12.14 and 3.13.5; Ruff lint and format check; `uv run --locked --no-sync python -m benchmarks.spikes.foundation` | 47 tests passed on each interpreter. Validated ordered IDs, configuration defaults, positive and invalid inputs, detached coordinates, policy constraints, graph JSON equivalence, and explicit and unspecified stereo. Lint and types passed. Actual sample `CCO`, formula `C2H6O`. | `benchmarks/artifacts/m1/ethanol.json`, ADR 0003 |

| 2026-12-10 | M2 direct generation | `uv run --locked --no-sync pytest`, `mypy src/dublbond` on Windows CPython 3.12.14 and 3.13.5. Ruff lint and format check. `python -m benchmarks.manual_generation` plus local resvg PNG rendering and visual review. | 64 tests passed per interpreter. Eleven of eleven manual originals produced valid candidates. Verified preserved topology by contraction, exact minimum budgets, deterministic placement, and the three connectivity modes. Reviewed the six-way junction and figure-eight artwork. | `benchmarks/artifacts/m2/` |

| 2026-12-10 | M3 safe input and topology | `uv run --locked --no-sync pytest`, `mypy src/dublbond` on Windows Python 3.12.14 and 3.13.5. Ruff lint/format. `python -m benchmarks.fixtures.corpus` and isolated Skan 0.13.1 `python -m benchmarks.topology_report --compare-skan`. | 97 tests passed per interpreter. 46/46 SVGs with known topology and 72/72 clean raster variants matched. Skan matched 71/72 with one extra JPEG zigzag cycle. Actual debug SVG/JSON and masks generated. The full corpus contains 50 original SVGs and 400 raster variants. | `benchmarks/artifacts/m3/`, ADR 0004 |

| 2026-12-10 | M4 working baseline | `uv run --locked --no-sync --python 3.13 pytest`, same for 3.12; Ruff and mypy. `python -m benchmarks.baseline --output benchmarks/artifacts/m4/verified`; `uv build --no-sources --offline`; fresh offline wheel install and `dublbond generate` on original butterfly SVG. | 102 tests passed on each Python. All 18 cases across six examples × three file types generated sanitized hydrocarbon molecules and real SVG, PNG, SMILES, MOL, and JSON. MOL readback validated identity and coordinates. Per-case mean source-to-bond distance 0.00085–0.00594 normalized units, elapsed 0.040–0.116 s including artifacts on this run. RDKit artwork reviewed. | `benchmarks/artifacts/m4/verified/`, `benchmarks/artifacts/m4/wheel-smoke/` |

| 2026-12-10 | M5 fragment engine | Windows Python 3.12.14 and 3.13.5 pytest, Ruff and mypy. `python -m benchmarks.fragment_evidence --output benchmarks/artifacts/m5/final` and actual Typer fallback smoke. | 117 tests passed per interpreter. All 42 templates attached and sanitized. Verified multi-bond caps, selected atom stereo, repeated instances, custom inclusion and restrictions, all three seeded modes, and five real example sets. The peptide example retained its artistic SVG and verified conventional MOL. | `benchmarks/artifacts/m5/final/`, ADR 0006 |

| 2026-12-11 | M6 scoring and optimization | `python -m pytest -q` on Windows Python 3.12.14 and 3.13.5, Ruff and mypy; `python -m benchmarks.optimization --output benchmarks/artifacts/m6/comparison-final.json`. | 124 tests passed per interpreter. Compared direct, coordinates only, greedy, beam, and hybrid/beam on 13 originals. Median held-out improvements over direct were +5.35, +5.42, +5.42 and +5.35 points respectively. Verified score bounds, source-frame comparison, pure reranking, shared budgets, partial cancellation, and deterministic repeats. | `benchmarks/artifacts/m6/comparison-final.json` |

| 2026-12-11 | M7 rendering and export | Cumulative Windows CPython 3.12.14 and 3.13.5 pytest, Ruff and mypy. `python -m benchmarks.export_evidence --output benchmarks/artifacts/m7/verified`. | 130 tests passed on each Python. Verified all seven formats, atom-mapped CXSMILES, stereo-safe MOL failure and conventional recovery, isotope-preserving explicit H, 1,200×600 transparent output at 300 dpi, aromatic circle fallback, file-level batch outcomes and multi-record SDF. Visually inspected adjacent labels, aromatic ring and expanded H output. | `benchmarks/artifacts/m7/verified/` |

| 2026-12-11 | M8 project archives and CLI | Windows Python 3.12.14 and 3.13.5 pytest, Ruff and mypy. `uv build --no-sources --offline` and fresh core-wheel CLI `doctor`, `generate --project`, `render`, and `export`. | 141 tests passed on each Python. Verified portable history, favorites, layout and identities after reopen; malformed manifests, unsafe paths and altered payloads rejected. Verified local library snapshots, recovery, selective cache invalidation, and CLI reranking and batch partial results. The installed core produced a saved butterfly project and six reopened exports. | `benchmarks/artifacts/m8/` |

| 2026-12-11 | M9 installed offline GUI | Windows Python 3.12.14 and 3.13.5 pytest, Ruff, mypy, MkDocs; frontend lint, TypeScript, build, three Vitest tests, two editor-study Playwright tests, and four production Playwright tests. A fresh cached-wheel Python 3.13 install ran all production tests under blocked external browser requests. | 142 Python tests passed on each interpreter. Verified source/mask, counted progress, one active job, cancel/retry, child exit/retry, stable 64-bit seed, identity under display changes, exact Host/Origin/session checks, project/style/favorites reopening, batch export, and generation using the mapped fragment drawn in the graphical editor. | `frontend/test-results/gui/`, `benchmarks/artifacts/m9/`, ADR 0008 |

| 2026-12-11 | M10 release corpus and audits | `python -m benchmarks.release_matrix` for both cohorts, `benchmarks.optimization --complete`, `benchmarks.release_examples`, `uv audit --locked`, and `npm audit`. | 450/450 inputs, 900 validated candidates, 46/46 known vector and 350/368 known raster topologies. Held-out median hybrid/beam gain +5.38 points with one lower-scoring case across the originals. Three sampled default presets met time goals. Python and updated npm audits reported zero findings. | `benchmarks/artifacts/m10/`, `docs/release.md` |
| 2026-12-11 | M10 local quality checks | Windows CPython 3.12.14 and 3.13.5 pytest; Ruff, mypy, MkDocs, frontend TypeScript, build, ESLint, three Vitest tests, and two editor-study Playwright tests. | 143 Python tests per interpreter. The six platform/Python binary resolution dry runs succeeded. The configured Linux and Apple Silicon workflows remain unexecuted locally. | `tests/`, `frontend/test-results/`, `benchmarks/artifacts/m10/wheels-*.txt` |

| 2026-12-11 | M10 release distributions | `uv build --offline --no-sources`, archive inventory and SHA-256 checks, fresh `pip install --no-index` for core and GUI on Windows 3.12.14 and 3.13.5, `python -I scripts/verify_wheel.py [--gui]`, and the four installed GUI Playwright workflows on each interpreter. | All four installs and smoke checks passed. The eight production browser executions passed with external browser routes blocked. The final rebuild has byte-identical runtime files and normalized bundled notice text. Windows Python 3.12 logged one transient connection reset during browser testing. | `dist/dublbond-1.0.0rc1-py3-none-any.whl`, `dist/dublbond-1.0.0rc1.tar.gz`, `dist/SHA256SUMS`, `benchmarks/artifacts/m10/browser-312/`, `benchmarks/artifacts/m10/browser-313/` |

| 2026-12-12 | Prepare and generate settings guide | `npm run build`, `npm run lint`, `npm run test`, and `npm run test:gui` against the bundled local GUI. | The guide explains all 14 settings in the form and preparation preview. The browser checked side-by-side placement at 1,250 px, stacked placement at 390 px, and accessible descriptions. Three unit tests and five GUI workflows passed. | `frontend/gui-tests/prepare-guide.spec.ts` |

## Benchmark log

M3 topology comparison used the original corpus manifest v1 with 50 designs, a fixed calibration/holdout assignment, and a preregistered clean raster set. The file-level topology observations, actual dependency versions, and elapsed measurements are in benchmarks/artifacts/m3/topology.json. M4 added 18 direct generation cases with seed 42 and hydrocarbon outline settings in benchmarks/artifacts/m4/verified/baseline.json. M6 added a fixed-bound, seed-42 comparison of 13 calibration and holdout originals. Actual scores and work counts are recorded in benchmarks/artifacts/m6/comparison-final.json. M10 measured all 50 originals and all 400 raster variants. See the per-image records and default-preset examples under benchmarks/artifacts/m10. The local benchmark ran on Windows. Cross-platform execution and owner visual calibration remain open.

## Open feasibility questions and blockers

M0 resolved the local feasibility questions above. Native Linux/macOS CI and later production gates remain open. Investigate the following as their milestones begin:

- Cross-platform dependency and installed wheel compatibility (M0/M10).
- Stable Ketcher port/atom selection mapping and fully offline WASM assets (M0/M9).
- Safe SVG renderer, exact transforms and font behavior (M0/M3/M7).
- Stereochemical serialization with arbitrary artistic coordinates (M0/M7).
- Raster junction topology, tiny features and near-touch preservation (M3).
- Chemical fragment matching, linear motif readability and budget-limited bridging (M5).
- Metric calibration to human aesthetics, search scalability and diversity (M6).
- Dense explicit H positioning and aromatic circles (M7).
- Package-name/trademark availability, employer/IP obligations, owner approval before release (M10).

## Decision records

- [0001. Local build and editor feasibility](docs/decisions/0001-m0-build-and-editor.md)
- [0002. Ordered molecular data and safe drawing exports](docs/decisions/0002-m0-coordinates-and-rendering.md)
- [0003. Absolute alkene stereo in an ordered graph](docs/decisions/0003-m1-stereochemical-identity.md)
- [0004. Raster pixel topology and reflected geometry](docs/decisions/0004-m3-topology.md)
- [0005. Direct converter baseline](docs/decisions/0005-m4-baseline.md)
- [0006. Local fragment assembly](docs/decisions/0006-m5-fragment-assembly.md)
- [0007. Fixed-canvas scoring and bounded search](docs/decisions/0007-m6-search.md)

## Release authorization

- [ ] Owner approves public GitHub release.
- [ ] Owner approves TestPyPI/PyPI upload and name clearance.
- [ ] Final test/benchmark and cross-platform status reviewed.

All publication steps are intentionally unchecked and require explicit approval.
