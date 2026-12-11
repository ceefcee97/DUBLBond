# DUBLBond — Coding agent instructions

## Read first

- `PLAN.md` is the authoritative product and implementation specification. `IMPLEMENTATION_STATUS.md` is the live record of verified progress. Read both before editing; inspect existing repository changes and preserve owner work.
- DUBLBond converts line art into **actual RDKit-valid molecular graphs** and separate artistic depictions. It is not a drug design or 3D stability prediction application. Never imply an arbitrary 2D layout is a physical conformation.
- Implement M0 through M10 sequentially; deliver a usable baseline at M4. Do not substitute mocks, screenshots, TODOs, empty candidate lists or fabricated scores for working features.

## Autonomy and execution

1. Choose the next unchecked task in the current milestone, inspect dependent interfaces and relevant tests, and implement a small complete change.
2. Add scientific unit/integration/property/regression tests and inspect generated artifacts where applicable. Run tests, lint/type checks and relevant benchmarks. Fix defects before passing the gate.
3. Update status with exact commands, actual results, environment/versions, artifact locations, unresolved risks and next task. Write ADRs for significant design changes or failed feasibility studies. Do not label a test passed if it was skipped/unavailable.
4. Make a local commit after each verified milestone; do not commit unrelated owner changes, secrets, private images or giant generated outputs. Do not push, publish, tag a release, create a remote repository or upload data without explicit owner authorization.
5. Routine engineering choices, dependency substitution with equivalent behavior, internal module names and benchmark-driven provisional tolerance tuning are permitted. Confirmed requirements/defaults, v1 scope, validity rules and offline constraints cannot be silently changed. If a required feature cannot be completed, document blocker and evidence; work on independent unblocked tasks and leave gate open. Ask owner only for material scope/requirement decisions, not routine engineering.
6. If session/context/time limits prevent completion, leave repository in a reproducible state, document current task and actual tests, and resume from status next session. No promise of work outside active execution.

## Non-negotiable scientific invariants

- RDKit is authoritative for sanitization, aromaticity, valence and supported chemistry. Every successful final graph and accepted edit must sanitize and satisfy palette, charge/radical, atom-budget and connectivity constraints. No dummy/query atoms, self-bonds or duplicate bonds in final molecules. No invalid result may be ranked/exported as success.
- Chemistry validity is mandatory; heuristic plausibility is informational with zero default ranking weight. Do not reject macrocycles or extended polyynes/cumulenes simply for unusual size/length. No drug-likeness, SA or 3D scoring in v1.
- Preserve explicitly provided/template stereo; leave unspecified stereo unspecified. Artistic coordinates must not infer or change identity. Test SMILES/MOL/SDF/CXSMILES round trips, report unsafe formats and offer conventional file + artistic artwork when necessary.
- Geometry, molecular identity, artistic/conventional coordinates and display settings are distinct. Use stable atom/bond IDs and explicit index mapping, record source provenance and topology changes. Geometry must not import RDKit. Core cannot import GUI.
- Do not mutate parent candidates or original geometry. Add explicit H on a copy, retain heavy coordinates, draw all H bonds in expanded view. Rendering and styling never affect canonical identity or ranking.
- Preserve deterministic ordering and fixed-seed + evaluation-budget reproducibility within controlled environment. Record actual seed/config/version. Cancellation or time-limited runs may differ. No silent budget overrun, palette relaxation or loss of features.
- Default mode hybrid; 250 heavy-atom limit, 20 Standard results, favor linear motifs; connectivity prefer connected within 3 score points. Default scores visual/drawing/topology/symmetry 70/20/5/5. Retain custom scoring, palettes and fragment editor.

## Software conventions

Python 3.12/3.13, uv + pyproject + lockfile, Hatchling, pip-compatible distribution. Windows x64, Linux x64, ARM macOS supported. React/TypeScript strict + Vite, FastAPI, Ketcher Standalone. Use one Python core for API, CLI, GUI. Python public functions typed, NumPy-style docstrings, explicit units/transforms, Ruff formatting/lint, mypy, pytest + Hypothesis, frontend Vitest/Playwright/ESLint/Prettier. Use versioned schemas and migrations. Do not over-engineer; modular cohesive implementation over gratuitous files/dependencies. Preserve existing user libraries and saved projects on upgrades.

Use actual commands defined in `pyproject.toml` and `frontend/package.json`. Expected starting commands after M0: `uv sync --extra gui`, `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/dublbond`, `npm ci`, `npm run build`, `npm run test`, `npm run lint`, `npm run typecheck`, `uv build`. Record platform CI results separately from local tests. Test real wheel installations, not only source checkout.

## Security and privacy

Fully local, offline after install, no accounts, telemetry, cloud service or remote runtime resources. Bind loopback only, validate Host/Origin/session, protect local API. Treat all uploaded SVG/XML/raster/ZIP/JSON/YAML/chemical files as untrusted. Reject unsafe references/scripts/entities and excessive resource use, prevent archive traversal, no pickle/untrusted binary deserialization, no arbitrary filesystem or shell access via API. Keep exact limits, test malicious fixtures. Use only appropriately licensed dependencies/assets and original benchmark art. Apache-2.0 and third-party notices. Do not use employer confidential data.

## Completion and reporting

A milestone passes only after actual implementation, executed required tests and reviewable evidence satisfy its gate in PLAN.md. A benchmark or external CI failure is not a pass. Record failed approaches and limitations, not just successes. For M10, provide fresh install smoke results, actual benchmark metrics, security/identity checks, docs, artifacts and owner release checklist. If any mandatory gate remains unverified, mark it pending/blocked and do not call the product release-ready. Publication is always a separate owner decision.
