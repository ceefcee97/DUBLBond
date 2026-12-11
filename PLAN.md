# DUBLBond — Master implementation specification

**Specification version:** 1.0 | **Target release:** v1.0.0 | **Planning completed:** 2026-12-10

This document is the authoritative implementation specification for a new repository. Read it with `AGENTS.md` and maintain `IMPLEMENTATION_STATUS.md`. No application implementation or benchmarks are represented as complete. All nine design phases were approved; engineering values marked provisional must be measured. Do not interpret illustrations or small exploratory experiments from planning as validated production results.

## 0. How to execute this plan

1. Inspect the repository and local tooling. Preserve existing owner work. Initialize only missing files. Read `AGENTS.md` and `IMPLEMENTATION_STATUS.md`.
2. Work through milestones M0–M10 in order. Within each milestone, implement tasks in dependency order, write tests, run them, inspect real outputs and record evidence. Small prototypes in M0 may precede production modules.
3. Record commands, results, environment, defects, benchmark results, decisions and remaining work in the status file and ADRs. If a gate fails, fix it or mark the milestone blocked; never claim completion on the basis of mock outputs or unexecuted tests. Work on independent unblocked tasks where possible without bypassing gates.
4. Use the simplest working implementation first. Optimize after profiling; replace dependencies only with evidence and equivalent functionality. Public requirements are not negotiable by the agent. Provisional settings may be changed with benchmarks and documented rationale.
5. Make one local commit per verified milestone (if Git is available and the working tree can be safely isolated). Do not push, create remote repositories, upload data, publish packages or create releases without explicit owner approval.
6. At M4, produce real SVG/PNG/MOL/SMILES examples for review; continue implementing later milestones without requiring routine approval. At M10 deliver built artifacts, test reports, documentation, known limitations and release checklist. Public release remains owner-gated.

**Requirement language:** MUST = confirmed or necessary invariant; SHOULD = proposed engineering default, may be refined with evidence; MAY = optional implementation choice. FUTURE = not part of v1. A failed capability must be reported rather than silently substituted. No goal here guarantees success for every arbitrary drawing, every palette or every atom budget.

## 1. Product definition and scope

DUBLBond converts clean vector graphics and raster line drawings into actual molecular graphs and artistic chemical depictions that resemble the source. It is a creative chemistry tool, not optical recognition of existing chemical diagrams, drug discovery, a synthesis planner or a prediction of 3D shape/stability. Geometry and molecular identity are separate. A single drawing can have many valid chemical interpretations; an identical SMILES can have many artistic layouts. Users include nonchemists, artists and chemists.

### 1.1 Confirmed requirements register

| Phase | Approved requirements |
|---|---|
| 1 | Hybrid/multiple artistic modes; SVG and raster line art; connected preferred but disconnected allowed; customizable palettes; Python API, CLI and local GUI; prioritize resemblance within valid chemistry. Initial Level 2 realism subsequently relaxed by Phase 5. |
| 2 | SVG, PNG, JPEG; centerline default and contour option; native SVG with raster fallback; conservative cleanup; preserve gaps unless optional repair enabled; independent image detail and molecular resolution; automatic preprocessing with optional review; intermediate artifacts only in debug mode. |
| 3 | Connected crossing default, retain alternatives; preserve original topology by default, document changes during generation; preserve high-degree junctions until chemistry stage; automatic soft symmetry; propose low-impact bridges; automatic feature importance with optional overrides; read-only graph inspector, later manual graph editing; topology-safe simplification and protected landmarks. |
| 4 | Outline, scaffold and hybrid v1 (hybrid default); 250 heavy atoms default maximum; favor linear motifs; large macrocycles allowed; mixed organic default palette; full graphical custom fragment editor v1; stereo unspecified unless provided/template; 20 final candidate target; rule-based then optional solver if justified; artistic and conventional depictions; fully drawn hydrogens. |
| 5 | C, N, O, S, P, B, Si, H and halogens (v1 operational set F/Cl/Br/I; other halogens require tested palette support); net neutral default, intentional charged motifs; radicals off by default, custom opt-in; only basic chemical validity required; no special length caps on polyynes/cumulenes; defer 3D validation; skeletal/condensed/fully expanded; summary validity and plausibility scores; no drug-likeness or synthetic accessibility; Kekulé/circle options. |
| 6 | 70/20/5/5 visual/drawing/topology/symmetry weights; plausibility informational zero default; multiscale geometry + rendering; greedy baseline then beam; automatic anchored coordinate refinement; chemical and artistic diversity; connected preference within 3 points; fewer atoms on ties; rerank/regenerate with custom weights; Quick/Standard/Thorough/Custom effort. |
| 7 | SMILES, CXSMILES, MOL, SDF, SVG, PNG, JSON; V3000 default, V2000 option; monochrome default; custom colors, fonts, backgrounds, widths, padding; pixel and physical print dimensions/DPI; comparison, overlays, error maps; interactive atom/bond inspection; complete save/reopen; individual/batch export; optional annotations/metadata, no watermark. |
| 8 | Local React + FastAPI GUI; progressive disclosure; Ketcher Standalone; generated structures read-only; one active generation job, internal parallel processing; preserve history/favorites/configs; manual save + recovery; global libraries + project snapshots; full CLI; pip with precompiled frontend; offline, no accounts/telemetry; original example images and real pregenerated artwork. |
| 9 | DUBLBond; Python 3.12/3.13, evaluate newer; Windows x64, Linux x64, Apple Silicon macOS; uv/pyproject/pip; Apache-2.0; unit, integration, property, regression, security, GUI tests; ~50 original benchmark designs with raster variants; cross-platform GitHub Actions from M0; full docs/examples; owner-approved GitHub/PyPI distribution; sequential verified milestones; bounded autonomy; local milestone commits only. |

### 1.2 Reconciliation and non-goals

- Phase 5 overrides Phase 1/4 chemical realism penalties. Large rings, long conjugated chains, cumulenes and polyynes remain allowed within valence, palette and resource limits. Informational heuristic plausibility may flag unusual chemistry, but never rejects or penalizes by default. A custom scoring configuration may explicitly give it a nonzero weight (Phase 6); disclose this. No arbitrary hard maximum ring size except budget or explicit palette restriction. No default drug-likeness/SA/PAINS filtering. Do not equate sanitization with experimental realizability.
- The graphical fragment editor is required, but generated molecular artwork and source graph editing are read-only in v1. Feature importance overrides are provided via settings/feature ID selection and API/CLI, not interactive topology editing.
- Explicit H display is not a generation strategy, does not affect heavy-atom budget, ranking or molecular identity. Preserve specified stereo; do not infer stereo from artistic coordinates. If a drawing/export cannot express specified or unspecified stereo safely, report it and provide a safe alternative rather than silently changing it.
- Initial scope excludes photographs, OCR, general filled-region mosaics, synthesis prediction, 3D conformer generation/viewer, interactive edits to generated molecules, native installers, cloud accounts, public hosted app, GPU or ML dependencies. Contour tracing of a filled region's outline is supported; no guarantee of meaningful filled-photo interpretation. No PDF export required.
- Project branding: `DUBLBond`, distribution/import/CLI `dublbond`, repo `DUBLBond`. Name availability/trademark/IP clearance is not established; owner checks before publication. Use personal/public resources only, no employer confidential inputs.

## 2. Architecture and engineering environment

Dependency direction: API/CLI/GUI -> orchestration/configuration -> independent scientific modules -> toolkit adapters. Geometry/preprocessing must not import RDKit; core must not import GUI, HTTP or React. Scoring consumes geometry, chemistry and a standardized renderer; renderer never imports optimizer. Validation is shared by builders, edits, import/export, custom library, and API. Persist structured data, not executable objects. No network at runtime other than same-origin loopback GUI.

```
DUBLBond/
  PLAN.md AGENTS.md IMPLEMENTATION_STATUS.md
  README.md LICENSE CHANGELOG.md CONTRIBUTING.md SECURITY.md THIRD_PARTY_NOTICES.md
  pyproject.toml uv.lock .gitignore .pre-commit-config.yaml mkdocs.yml
  src/dublbond/
    __init__.py api.py config.py models.py pipeline.py exceptions.py cli.py
    preprocessing/   # native SVG, raster, normalization, adapters
    geometry/        # graph, intersections, topology, landmarks, symmetry, bridges
    chemistry/       # builder, placement, linkers, rings, junctions, candidates
      strategies/    # outline, scaffold, hybrid
      fragments/     # registry, ports, fit, assembly
    validation/      # hard validity, alerts, stereo, round trips
    optimization/    # metrics, operators, search, refinement, ranking, diversity
    rendering/       # layouts, labels, H, aromatic, SVG/raster, overlays
    export/          # molecular and art formats, batch
    project/         # archive, schema migrations, libraries, recovery
    gui/             # server, routes, jobs, schemas, static/ compiled frontend
    data/            # versioned fragments, palettes, presets, examples, notices/fonts
  frontend/          # React+TS+Vite source, package.json, package-lock.json, tests
  tests/             # unit integration property regression security e2e fixtures
  benchmarks/        # source designs, generator, manifest, scripts, reference reports
  examples/          # notebooks, Python, CLI, YAML configurations
  docs/              # user-guide, api-reference, algorithms, development, decisions
  .github/workflows/ # CI, audits, release build (no automatic publishing)
```

Keep cohesive modules rather than hundreds of tiny files; split as complexity warrants. Use Python 3.12 primary, 3.13 required; supported OS Windows 11 x64, Linux x64 (document minimum glibc), macOS ARM64. Newer Python and other architectures optional after wheel checks. Use uv + locked dev environment, Hatchling build, pip distribution; npm ci and lockfile for JS, pin a supported Node LTS for dev/build. PyPI wheels must install without compilers or Node for supported systems. `gui` extra installs backend dependencies; precompiled frontend assets ship in wheel even for core installs unless an equivalent two-package approach is documented. Core imports must not require GUI deps. Verify sdist also contains required assets or a documented reproducible build path. No CDN assets.

| Dependency | Role / decision |
|---|---|
| rdkit | Sole chemistry authority, editable graph, valence/aromaticity, stereo, drawing, H, serialization |
| numpy, scipy | Arrays, distance fields/KD-tree, alignment, least-squares |
| networkx, shapely | MultiGraph, topology, STRtree intersections, polygonization |
| scikit-image, Pillow | Threshold, thinning, image load/EXIF/alpha, PNG metadata |
| svgelements, defusedxml | Native SVG extraction and safe XML preflight |
| resvg_py | Preferred SVG rasterizer, verify wheel/font/security and fidelity in M0 |
| pydantic, PyYAML | Versioned schemas and safe config parsing |
| typer, platformdirs | CLI, user data paths |
| FastAPI, uvicorn, python-multipart (if upload route requires) | GUI extra, local HTTP |
| React, TypeScript, Vite, Ketcher React/core/standalone | GUI, locally bundled WASM/fonts/assets |
| Skan, OpenCV, svgpathtools, CairoSVG, OR-Tools | Evaluate only if baseline fails; not mandatory dependencies |
| pytest, pytest-cov, Hypothesis, Ruff, mypy, pre-commit | Python development |
| Vitest, Playwright, ESLint, Prettier, MkDocs | Frontend tests/style, docs |

Resolve and record actual versions in M0, no invented pins. RDKit PyPI lists wheels for the chosen Python/platform matrix; verify all transitive dependencies. Prefer wheels for clean installs. `uv sync --extra gui` with dev group, `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src/dublbond`, `npm ci`, `npm run build`, `npm run test`, `npm run lint`, `npm run typecheck`, `uv build`. Define actual scripts in M0 and document working commands. Audit Python/npm dependencies and licenses including bundled WebAssembly/fonts, pin CI actions to trusted immutable revisions where practical. Apache-2.0 license, include notices, no unlicensed example images.

## 3. Data contracts and invariants

Use typed dataclasses or Pydantic models with explicit versioned JSON DTOs. In-memory arrays float64 `(N,2)`, serialized finite JSON number arrays; no NaN/Infinity. Coordinate convention normalized Cartesian y-up, origin at foreground bounds lower-left, longest extent 1; preserve aspect and original viewport and both forward/inverse affine transforms. For zero extent use nonzero reference scale and represent isolated point; blank input errors. Use stable source and geometry IDs (deterministic sorted order, no Python randomized hash). Molecular atom/bond IDs persist through edits, not RDKit indices; new IDs unique within candidate lineage. Keep explicit bijection stable ID -> current RDKit atom/bond index, validate after every edit. For candidate serialization store stable atom order and coordinates, graph identity and provenance; never assume canonical SMILES order matches original atom order.

| Model | Required fields |
|---|---|
| `SourceImage` | ID, safe source bytes/reference, SHA256, format, original dimensions, viewport/EXIF, normalized transform, warnings |
| `GeometricPath` | ID, polyline, closed flag, stroke width estimate, source refs, origin, protected landmarks; isolated point allowed |
| `GeometryDocument` | paths, dimensions, transforms, source metadata, optional diagnostic masks, warnings, processing log |
| `GeometricNode` | ID, x/y, kind, protected, importance [0,1], source refs, incident edge ends/directions |
| `GeometricEdge` | ID, endpoint IDs, ordered polyline, length, curvature, importance, source refs, origin, landmark IDs |
| `IntersectionEvent` | position, stroke/half-edge IDs, connected default, alternatives (explicit pairings), heuristic confidence/category |
| `GeometricRegion` | boundary refs, area, perimeter, circularity, nesting, shared edges, source importance |
| `SymmetryRelation` | axis, confidence, matched feature IDs and transforms |
| `BridgeCandidate` | component IDs, endpoint or projected edge location, path, geometric cost, reason |
| `GeometryGraph` | MultiGraph with explicit edge keys, nodes/edges, intersections, regions, symmetry, bridges, invariant report |
| `FragmentTemplate` | ID/version, name, mapped dummy-atom SMILES, ordered atom IDs/coordinates, ports, allowed roles/categories, equivalence classes, restrictions, capping, weights |
| `Port` | local ID, dummy and neighbor IDs, unit outward direction, allowed external bond orders, required flag, cap rule, compatibility labels |
| `Palette` | ID/version, element/bond permissions, charge/radical policy, motif preferences, allowed/banned fragments/SMARTS, ring policy |
| `MolecularCandidate` | ID, parent/edit history, sanitized Mol (in-memory only), canonical isomeric SMILES, stable atom/bond IDs, artistic coordinates, mapping source feature -> atom/bond IDs and inverse, fragment/port provenance, topology edits, generation mode, seed, palette snapshot, scores, validity report, warnings |
| `ValidationReport` | valid bool, machine-readable errors/warnings with affected IDs, formula, H/heavy counts, components, charge, radicals, stereo info, heuristic plausibility value or unavailable reason |
| `ScoreReport` | metric version, raw directed distances, precision/recall per tolerance, normalized V/D/T/Y/C, applicability flags, final score, ranking policy version |
| `GenerationResult` | status, candidates, requested/returned counts, source/config hash, evaluation stats, termination reason, diagnostics, timings, versions |
| `Project` | schema/version, source, geometry, immutable generation runs and candidate records, favorites, palette/fragment snapshots, rendering configs and provenance |

Do not serialize RDKit objects with pickle or accept binary executable formats. Use explicit ordered graph DTO (atoms element/isotope/charge/radicals/H state/chirality; bonds endpoints/type/stereo; stereo references) plus V3000 or CXSMILES and identity verification. Prototype exact supported stereo representation in M0; enforce supported chemistry and reject unsupported query/reaction/polymer constructs, rather than corrupting them. Use canonical isomeric SMILES with transient maps stripped for chemical identity, preserving intentionally assigned isotopes/stereo. Canonical SMILES is not geometry. Version graph, candidate, scoring, fragment, palette, project and config schemas separately. Keep original source/graph immutable; derive alternatives as copies with edit records. All arrays/coordinate changes copied across candidates. Use safe read-only public views or copies.

## 4. Configuration defaults and public behavior

Use one typed configuration across API, CLI, GUI. Unknown keys, contradictory hard restrictions, bad types and ranges are errors. Explicit arguments/flags override loaded config, which overrides built-in defaults; saved project settings apply when reopening and are snapshotted per new run. UI controls and YAML use same keys; CLI may use kebab-case aliases. Validate before computation. Example canonical YAML (values marked provisional below):

```yaml
schema_version: 1
preprocessing:
  tracing_mode: centerline
  detail_level: 0.8
  threshold_method: otsu
  polarity: auto
  noise_removal: conservative
  gap_repair: false
  svg_strategy: native_with_raster_fallback
geometry:
  crossing_policy: connected_with_alternatives
  preserve_topology: true
  protect_landmarks: true
  detect_symmetry: true
  generate_bridge_candidates: true
  importance_overrides: {}
generation:
  mode: hybrid
  palette: mixed_organic
  molecular_resolution: 0.6
  max_heavy_atoms: 250
  connectivity: prefer_connected
  num_candidates: 20
  random_seed: 42
  prefer_linear_motifs: true
optimization:
  effort: standard
  optimize_coordinates: true
  weights: {visual_similarity: 0.70, depiction_quality: 0.20, topology_preservation: 0.05, symmetry_preservation: 0.05, chemical_plausibility: 0.00}
  connectivity_preference_window: 3.0
  diversity: both
rendering:
  layout: artistic
  atom_display: skeletal
  aromatic_style: kekule
  color_scheme: monochrome
  background: white
  padding: 0.10
export:
  formats: [svg, png, mol, smiles]
  molfile_version: V3000
  dpi: 300
  include_metadata: false
  explicit_hydrogens: false
debug: false
```

Confirmed: 250 budget, 20 Standard results, linear preference, 70/20/5/5, 3-point connected window, mode/style/policy selections above. Engineering defaults: seed 42, resolution 0.6, detail 0.8, numeric thresholds, caps, fonts and search budgets. Candidate count independent of effort; selecting a preset may suggest a different count but explicit count wins. Palette defaults net neutral (total formal charge across final graph; warn if disconnected charged components), radicals false, common organic elements allowed; custom can change hard charge/radical policy. Macrocycles permitted. No arbitrary inference of stereochemistry. Presets must be inspectable/exportable and reproducible.

## 5. Image ingestion and preprocessing

### 5.1 Input safety and normalization

Accept file path/bytes from Python or uploaded bytes in GUI; sniff actual type, reject malformed/unsupported formats, animation/multi-image input or unsupported raster modes with clear message. Do not trust suffix, MIME or filename. Limit file size (initial 25 MiB), pixels (25 MP), SVG node/path/segment expansion, recursion and rasterization canvas. Pillow verify/reopen with decompression limits, EXIF transpose, composite alpha onto chosen background (white default), grayscale and determine polarity (border/background heuristic, override dark/light). Preserve source bytes for projects only within limits; no source SVG raw insertion into DOM. All SVG passes safe XML parsing and content allowlist before any parser/renderer. Reject DTD/entities, scripts/event handlers, foreignObject, remote or local file references, external CSS/fonts/images, unsafe URLs and recursive `<use>`; allow safe internal references only within bounded expansion. Reject unsafe input, not fallback around safety.

Normalize foreground coordinates after extraction; use shared source-to-canvas transform for comparisons, preserve viewport whitespace for export if selected. Handle empty inputs explicitly; preserve isolated foreground dots as point features (not necessarily noise). Export processing log and warnings; debug outputs only when requested, e.g. original/grayscale/binary/cleaned/skeleton PNG, paths SVG, graph SVG/JSON, config and timings. No untrusted SVG in debug viewer.

### 5.2 Native SVG

Parse safe XML using defusedxml preflight and svgelements adapter. Resolve viewBox, units, preserveAspectRatio, nested transforms, visible styling, stroke widths and safe internal references. Support line, polyline, polygon, rect (rounded if feasible), circle, ellipse, path (linear, quadratic/cubic, arcs). Split discontinuous subpaths, explicitly mark closed loops. For visible stroked paths in centerline mode use native centerlines; contour mode traces visible ink boundaries, using raster fallback when stroke expansion not supported. Filled-only shapes in centerline mode use boundary outline with warning or raster centerline if explicitly selected; define and document exact handling after M0. Native mode must not silently ignore clip/mask/dash/stroke semantics, text, complex styling or unsupported visible elements; if safe but unsupported, rasterize the whole document at bounded resolution and route through raster pipeline, warn. If faithful safe rasterization is unavailable, fail clearly. Use adaptive flattening with normalized chord error ~0.0005, recursion/sample limits; deterministic handling of closed paths, redundant vertices, zero-length segments. Retain source element/subpath refs and original transform. Test nested rotations/scaling, arcs, transformed viewports, overlaps, filled outlines, safe `<use>`, fallback and hostile SVG.

### 5.3 Raster path

1. Decode, orient, alpha composite, grayscale/polarity. Otsu default; manual threshold and adaptive Sauvola alternative (config validated); handle uniform images explicitly.
2. Conservative cleanup: remove only tiny suspected noise with pixel/relative size limits and preserve deliberate isolated points where possible. Do not fill gaps by default. Optional gap repair uses endpoint distance, tangent agreement and width; record every proposed/accepted edit and whether it connects components/creates cycles. Never conflate repair and later chemical bridging.
3. Centerline default: scikit-image Zhang-Suen skeletonization; compare Lee/medial axis if needed. Use distance transform for stroke width estimate. Contour: extract foreground boundaries (including holes) with marching squares, preserve nested contours and padding at image edge. No duplicate stroke boundary in centerline mode.
4. Extract pixel paths using deterministic traversal (8-neighbor with diagonal shortcut rules, junction cluster consolidation). Compare Skan vs custom traversal on ground truth. Handle all-degree-2 cycles, isolated pixels, adjacent junctions, tiny loops. Preserve junction exits, use pixel length diagonal weights. Record original pixel/branch provenance and confidence; avoid cluster collapse that erases real cycles. Compare Euler characteristic/components/holes using consistent foreground/background connectivity; raster ambiguity is not certainty.
5. Simplify polylines conservatively with protected landmarks (see §6). Image detail changes tolerance, not molecular atom count. Record any topology loss. Return same GeometryDocument as SVG route.

## 6. Geometric graph construction

Build `networkx.MultiGraph` with explicit keys; self-loops and parallel paths allowed geometrically. Each edge stores its full polyline; vertices alone do not describe curves. A geometric node need not become one atom. No chemical restrictions in this module.

- Index line segments using Shapely STRtree; detect segment intersections, self-intersections, overlaps and endpoints. Split at true connected intersections, cluster only numerical-equivalent points (initial 1e-6 normalized). Do not join close but disjoint paths by numerical tolerance. For raster, use reconstructed junction connectivity; avoid reintroducing spurious connections from approximated curves. Merge coincident segments retaining all provenance; preserve distinct parallel paths. Retain each half-edge orientation and source continuation for crossing alternatives.
- Default connected: shared endpoints, T/Y, X; X and tangencies marked ambiguous, store independent-path alternatives and pairings. Never assume separate SVG paths imply disconnected; evidence only. Search may choose alternate interpretations, record original vs selected. Avoid accidental crossings introduced by simplification.
- Create degree-2 anchors only where needed (loop anchor, corners or protected landmarks); store other samples on edges. For closed paths without junction create deterministic anchor/self-loop; preserve isolated point. Protect endpoints, junctions, important corners (~30° turning change initial), critical landmarks. Use RDP per anchor interval then test graph-level intersection and topology invariants; roll back unsafe simplification. Detail tolerance adjustable independently of molecular resolution.
- Analyze components and cycle rank `E - V + C` counting multiedges/loops; use multigraph-aware bounded cycle basis via edge subdivision or explicit algorithms; no exponential exhaustive enumeration. Identify enclosed planar stroke regions separately via polygonization of noded geometry; graph cycles and regions need not coincide at independent crossings. Store perimeter, area, aspect, circularity `4πA/P²` for simple regions, nesting and shared edges.
- Feature importance: deterministic combination of path length, corners, bridge/articulation status, region membership, symmetry and user overrides. Keep short isolated features significant via per-feature weight floor. No automatic branch deletion. Expose importance overrides by feature ID, with GUI list/advanced settings, no graphical topology editor in v1.
- Symmetry: detect vertical/horizontal reflection of source about bounding center, compare arclength-sampled geometry in fixed canvas via bidirectional distances (initial tolerance 0.01), match compatible node/edge types and directions, record confidence/correspondences. Soft preference only; arbitrary axes, rotation and repeated local patterns future. Do not penalize nonsymmetric source. Paired graph edits when possible; reject if chemistry/stereo conflicts.
- Bridge proposals: enumerate nearest compatible locations between source components (endpoints and sampled edge projections), stable sorted cost by normalized distance, alignment, importance, crossing and symmetry. Initial candidate distance up to 0.15 normalized; adapt/expand when strict mode requires if within budget. No mutation of source; project insertion on edge must split it explicitly if selected. MST/forest over component graph as baseline, retain alternatives for chemically compatible bridges. Limit candidates per component pair, record truncation.
- Validation: finite coordinates, consistent edge ends, nonzero paths except isolated point, IDs unique, all provenance resolvable, original preserved. Test component/cycle rank, no new unintended intersections, canonical fixtures and alternative crossings. Report ambiguity and any lost topology, not silent success.

## 7. Molecular generation engine

### 7.1 Direct outline baseline and atom budgeting

Implement first with manually defined geometric graphs, before integrating real images. Use RDKit `RWMol`, neutral all-carbon single-bond baseline (allowed palette), cap with implicit H. For a simple path length L estimate bond count `max(1, round(L / target_bond_length))`. Determine a global target length from total path arclength, resolution slider, and atom budget. Reserve mandatory junction expansions, loop minima, landmarks, fragment atoms and bridges; use deterministic largest-remainder or monotone bounded search for allocating extra atoms under budget. Resolution 0–1 controls target density, not a promise to consume max budget. Account shared endpoints once, and count actual heavy atoms after assembly. If budget cannot support mandatory topology, try allowed simplified/alternative mappings with recorded changes, otherwise explicit infeasible result. Never exceed hard budget. For an isolated feature consider a small valid labelled atom/group or motif within allowed palette; record any omission, and treat point features in scoring.

Sample by arc length between anchors, recursively subdivide where chord error exceeds chosen tolerance, redistribute for length consistency, preserve endpoints and important corners. For closed loops choose at least 3 distinct atoms; self-loop expands to cycle (no self-bond). Parallel edges expand into distinct paths with internal atoms as needed so there is never a duplicate molecular bond. Atom positions finite; detect coincident nonbonded atoms, protect attachment geometry. Assign stable IDs before edits. For long straight paths, unlabeled collinear saturated carbon chains are ambiguous: prefer linear alkynes, para-phenylene, aryl-ethynyl, suitable conjugated/heteroatom motifs; use small zigzags when allowed/necessary. Linear preference soft, no special cap on long polyynes/cumulenes. Do not use arbitrary charges/radicals to repair geometry. Baseline may start with zigzags; final outline/hybrid/scaffold must evaluate linear options where applicable.

### 7.2 Junctions and rings

For degree d <=4 use carbon single-bond junction where palette permits; other atom types only in valid environments. For degree d>4 preserve all incident paths by local connected carbon tree expansion: k >= ceil((d-2)/2) (at least 1), because 4k-2(k-1)=2k+2 external ports. Use ordered angular groups to distribute incident paths along backbone/tree, choose noncoincident positions and re-fit connections. Six-way example `CC(C)(C)C(C)(C)C`. Alternative multi-substituted aromatic ring e.g. hexamethylbenzene `Cc1c(C)c(C)c(C)c(C)c1C`. These are valence examples, not guaranteed physical geometry. For palettes excluding C use compatible library alternatives or fail. High-degree expansion may introduce local edges/cycles, record changes and map original junction to subgraph. Branch removal last resort only where allowed, penalized and documented.

Treat simple closed loops as ring paths, assign minimum 3 and size by perimeter/landmarks/budget. Evaluate conventional 5/6-membered aromatic or saturated templates when geometrically compatible; permit all ring sizes within budget/palette. Shared source edges should map to shared molecular edges when fused-ring solution valid; implement simple fused templates first, fallback to valid graph construction or other documented candidate. Do not make arbitrary large polygons aromatic. RDKit handles aromaticity/Kekulé validity. Preserve independent cycles via provenance contraction, not raw ring-count equality.

### 7.3 Fragment library and assembly

Initial target ~30–50 curated, tested templates; generate substitution variants deterministically from valid scaffolds (ortho/meta/para, multiport positions). Include aliphatic chains/branch centers, cycloalkanes, benzene, pyridine, pyrrole, furan, thiophene, piperazine, naphthalene, alkene/alkyne, ether, amide, ester, terminal motifs, peptide-inspired linkers. Include supported B/P/Si/S and halogen motifs when chemically valid; all allowed elements must be accepted in valid custom templates even if not many built-ins. Example mapped SMILES: `[*:1]CC[*:2]`, `[*:1]C#C[*:2]`, `[*:1]C#CC#C[*:2]`, `[*:1]c1ccc([*:2])cc1`, `[*:1]C(=O)N[*:2]`, `[*:1]O[*:2]`, `[*:1]c1cc([*:2])cc([*:3])c1`. Validate every template and all permitted attachment/cap operations; count atoms excluding dummy ports. Template is connected, each dummy degree one, unique positive local map number, no other query atoms/bonds, finite coordinates, allowed bonds, explicit compatible cap policy. Required ports cannot be left open; unused optional ports are capped only if sanitization verifies appropriate valence/H count (do not blindly replace multiple-bond ports with one H).

Fit by matching role (linker/junction/ring/terminal), attachment count and bond types, available space, palette, directions and symmetry. Use rigid/similarity transformations (translation/rotation/uniform bounded scale), enumerate port permutations for small degree or solve assignment with angular/position cost. Use Procrustes/Kabsch-style alignment for correspondence; avoid reflections of stereospecified geometry unless depiction remains consistent and identity preserved. Cost position + angle + size + overlap, normalized; store alternatives. Fit candidate to source features before creating assembly. Use capped shortlist per feature, bounded backtracking when local choices clash. Rigid fragments by default; permit bounded local refinement only if template allows.

Assembler: unique instance port IDs, explicit match pairs, verify both compatible, use `molzip` or RWMol controlled edits with correct index remapping. Delete dummies, add actual bonds, preserve stereo and IDs; recompute valence, H and aromaticity; verify fragment identity after attachment, no dangling ports. Do not sanitize arbitrary incomplete assemblies as final; use valid capped intermediate states or internal partial graph with reserved ports, then sanitize complete candidates. Every accepted graph edit operates on copy/transaction. Use regression tests for aromatic N/[nH], tetrahedral stereo, E/Z, repeated template instances, conflicting mappings, optional capping, double/triple attachments and atom order changes. Failed operations return typed errors, never mutate parent.

### 7.4 Strategies and palettes

- Outline: prioritize path tracing, valid linkers, junction resolution, macrocycles. Use minimal scaffolds where necessary.
- Scaffold: identify important features/regions/junctions, choose recognizable library motifs, connect them using matching linkers, preserve resemblance and provenance. Fallback to tracing where no scaffold fits, record fallback.
- Hybrid (default): combine both per region, retain several alternatives, use common builder/validator. No three independent chemistry implementations. Mosaic future.
- Built-in palettes: `hydrocarbon` (C/H only), `aromatic` (favor aromatic motifs but permit compatible linkers), `mixed_organic` (default; organic elements C,N,O,S,P,B,Si,F,Cl,Br,I,H; favor common C/N/O motifs), `peptide_inspired` (prefer amides and amino-acid-derived motifs; not necessarily sequence-defined peptide). Define machine-readable allowed elements/bond types, hard SMARTS exclusions, charge/radicals, required/allowed fragment settings, soft preferred motif weights/heteroatom fraction and linear preference. If aromatic permitted, treat Kekulé vs aromatic representation consistently after sanitization. User restrictions override preferences; no silent palette relaxation. Custom fragment editor and config use same validation. Palette conflicts fail before search when detectable.
- Rule-based atom substitution/bond assignment: start with valid local motif, propose carbon->eligible heteroatom, unsaturation or ring aromatization only if sanitized and palette-compliant. No global solver required; CP-SAT optional later only if benchmark demonstrates need. If used, account charge states/allowed valences and Kekulé assignment; still validate with RDKit.

### 7.5 Connectivity and candidate creation

Modes `strict_connected` (one connected graph or fail), `prefer_connected` (try bridges, retain valid disconnected alternatives), `preserve_components` (do not add inter-source-component bridges; alternative crossings only per policy). Select possible chemical attachment points with capacity and compatible linkers, score introduced strokes/crossings, choose MST-like low-cost set then alternative bridging if needed. Revalidate and budget after each bridge. Do not delete isolated features just to force connectivity. Strict mode cannot return disconnected candidates as success. Record bridge origin separately from source gap repair.

Produce initial valid candidates across applicable strategies, motif choices, sampling, crossings, ring sizes and bridges. Use seeded RNG with stable ordering and candidate-specific sub-seeds; retain parent history and source-feature mappings. Canonical SMILES for identity, separate coordinate hash for depiction. Target 20 distinct final candidates in Standard; no guarantee if infeasible. Search and generation must count work against budgets, including failed edits. Expose detailed logs only when debug; UI validity/plausibility summary and actionable errors when no results. No dummy/query atoms in final structures.

## 8. Validation and scientific limitations

Use RDKit sanitization on every completed graph and accepted modification. Separate hard chemical validity from descriptive plausibility and drawing quality. Hard validity: sanitize (valence, Kekulé/aromaticity, conjugation, radicals, hybridization), allowed elements/bonds/charges, no query/dummy atoms or bonds, self-bonds/duplicates, finite correctly mapped coordinates, heavy-atom limit, connectivity, preserved explicitly assigned stereo, canonical isomeric SMILES round trip. Apply rules to sanitized state; reject unsupported bond types (e.g. coordination) unless expressly supported by tested palette. No reliance on a homemade valence table; use RDKit allowed valence and validated port rules. Radical and charge policies independent: default net neutral with intentional charge motifs, radicals disabled, custom override allowed. Do not generate arbitrary charged motifs to repair difficult nodes. Report potential unspecified atom/bond stereo with RDKit `FindPotentialStereo`; do not autoassign from drawing. Identity comparison includes isotopes, H count, charges, radicals and specified/unspecified stereo, not transient atom maps.

Plausibility score (0–100) is informational, explicitly labelled heuristic and not a probability of stability or synthesis. Initial rule catalog versioned YAML/SMARTS with names, severity, weights, source/rationale; examples: unusual strain contexts, bridgehead unsaturation, steric congestion, unusual bonding. Do not penalize macrocycle size or long polyynes/cumulenes by default in ranking; no special hard limits. A simple provisional score `100*exp(-sum(weight * normalized_alert_count))`; normalize by eligible motifs/size when justified; missing metric -> unavailable, not fake 100. No clinical/drug-like filters. Default score weight 0; only apply if user explicitly changes weight. No 3D embedding/force field validation in v1. UI displays validity and heuristic plausibility summary only, not a full report by default; machine-readable diagnostics remain available via internal result/API/debug for tests and failure reasons. No generated molecules should be advertised as physically realizable solely because they pass validation.

## 9. Scoring, ranking and search

### 9.1 Visual metrics and reference representation

Compare all candidates against the same normalized source canvas, not independently recentered or rescaled. Freeze aspect/transform, standard black/white skeletal rendering, stroke width, aromatic Kekulé notation, label settings and resolution for scoring; user rendering toggles never change scores. Use source geometry after preprocessing for primary target and record preprocessing loss; use original source mask as supplemental visual reference. Standardized rendered comparison should compare a normalized stroke rendering of selected target geometry (same thickness) vs actual molecule with labels and multiple bond strokes, with original image comparison for GUI; contour targets must not be compared to filled masks. Test fixed mapping through renderer (RDKit often automatically fits, so explicitly set drawing transform or render with custom transform adapter). Include isolated features and per-feature coverage floor; no disappearing eyes just because few pixels.

For source A and candidate B sample by arclength at common fixed spacing (initial ~0.002 normalized, cap total samples and preserve length weights), deduplicate coincident points where appropriate, include isolated features with floor weight. Candidate geometry uses heavy-atom bond centerlines, include atom-only features. Bidirectional nearest distances with SciPy cKDTree or raster EDT; `d(A,B)=mean_a min_b ||a-b||`, `D=(d(A,B)+d(B,A))/2`. Source→candidate measures omission, reverse measures extra strokes. Empty target is preprocessing error; nonempty target vs no visible candidate gives zero visual score (or reject if unusable). At tolerance t: recall R=fraction of A within t of B; precision P=fraction of B within t of A; F1=2PR/(P+R), zero when denominator zero. Compute at t=0.005,0.015,0.03 (fine/intermediate/coarse initial), weights 0.25,0.40,0.35. Store directed values separately. Use weighted sample lengths and source importance; cap extreme sample counts deterministically. Hausdorff/percentile max error and SSIM optional diagnostic, not mandatory score.

Provisional executable metric: `G=100*(0.5*exp(-D/0.015)+0.5*sum(t_weight*F1(t)))`. Render metric R uses analogous distance/coverage on standardized raster ink masks with fixed 1024 longest side and coordinate transform; weight visible ink consistently, derive skeleton/edge samples if needed and document choice. `V=0.75*G+0.25*R`. Use coarse resolution for search, full reference for final ranking, verify no severe ordering drift. Values are initial calibration hypotheses, not experimentally established; adjust with ADR and benchmark. Export coverage/precision maps using distances, colors distinguish missing vs extra strokes; support overlay toggles without changing scores.

### 9.2 Drawing quality, topology, symmetry

Drawing D (0–100): deterministic context-aware penalties for extreme drawn bond length ratios, unrelated atom collision, unintended bond intersections or overlaps, label collisions, visually invisible collinear unlabeled intermediate carbons, distorted template geometry, ambiguous stereochemical notation. Do not treat linear sp centers as wrong; chemical labels and multiple bonds may resolve collinearity. Normalize bond lengths by median or target; penalties per relevant local feature, not raw atom count. Provisional implementation `D=100*exp(-sum(w_i * normalized_penalty_i))` with equal category weights initially, tune using canonical examples; store components. Distinguish intentional independent crossing from ambiguous visual intersection; render with gap only when needed and not misleading. In severe cases fallback or report unreadable depiction; never claim a visually ambiguous drawing unambiguously identifies every atom. Conventional view is alternate, not proof of art quality.

Topology T: evaluate source provenance rather than raw chemical ring counts. Contract inserted degree-two chains and local junction/scaffold substitutions; verify path endpoints, important branches, cycles and landmark correspondence remain represented. Penalize missing/changed source features by importance, opening a protected loop, accidental connectivity, added bridges lightly; no penalty for legitimate subdivision or documented local ring substitution preserving incidents. Alternative ambiguous crossings compared against selected recorded interpretation (record difference from default). Initial T=100*weighted fraction of preserved source features minus bounded penalties for unexplained edits/bridges, clipped. Symmetry Y: if source symmetry confidence passes calibrated threshold, evaluate matched features' reflection error and equivalent motif/element/bond assignments (initial equal geometry and chemistry weight). If no applicable symmetry, omit objective and redistribute weights. Use soft preference, not hard. Keep scoring versions and raw metrics.

### 9.3 Ranking and diversity

Default total `S=0.70 V+0.20 D+0.05 T+0.05 Y+0.00 C`. Each metric [0,100]; nonnegative weights normalized, all-zero configuration error; exclude inapplicable/unavailable metrics, re-normalize applicable weights or error if none. Validity mandatory before ranking; never trade it for score. Initial implementation quality tie tolerance 0.1 points, prefer fewer heavy atoms then stable candidate ID. Use deterministic sorting/bucketing, not nontransitive pairwise comparison. For prefer-connected: form shortlist from best raw score down to best minus 3 points; promote connected candidates within that shortlist, then order by quality/tie policy; remaining candidates by quality. Strict and preserve modes enforce connectivity rules first. This is a global shortlist policy, not a claim all connected candidates within any pairwise 3 points always win. Store raw score separately from rank. Diversity select after quality filtering: always retain best-ranked, remove exact duplicate graph+layout (canonical identity + coordinate/depiction hash with symmetry-aware matching or standardized raster hash), retain same chemistry with genuinely different layouts, use Morgan fingerprint/Tanimoto plus rendered/geometry distances. Start deterministic greedy quality/diversity selection within a configurable quality band (initial 10 points), fill remaining slots from valid ranked pool if needed, document diversity thresholds and rank policy. Do not promote extremely low-quality candidates solely for novelty. Preserve pre-diversity evaluated pool as bounded project data if practical; rerank existing saved pool only, regeneration explores new possibilities. Score changes never mutate chemistry.

### 9.4 Continuous refinement and discrete search

For fixed graph, use SciPy bounded least_squares or equivalent with residuals: source distance/feature correspondence, bond length consistency, context-aware angle/collinearity, overlap, anchors, symmetry. Use smooth approximations to discontinuous ranking metrics; cache source distance field. Protect mandatory landmarks exactly or within documented displacement bound; template groups rigid initially with bounded translation/rotation and linkers more flexible. Protect explicit stereo and drawing transform. Limit displacement (initial ~one target bond length for nonanchors), iterations and residual evaluations. Rescore exact objective, retain original if score worsens or validity/drawing invariants fail. 2D only, not molecular mechanics.

Discrete edits: add/remove atoms, substitute allowed atoms/bonds, replace linker/fragment, expand junction, resize ring, bridge/unbridge, change crossing alternative, paired symmetry edits. Each operator returns immutable candidate or typed failure, updates provenance and IDs, validates completed molecule before scoring; no arbitrary branch deletion except allowed documented topology change. Greedy baseline first, then bounded beam search: initialize from multiple generation seeds/strategies, enumerate deterministic or seeded subset of edits for each retained candidate, count failed/duplicate attempts, validate, coarse score, retain top beam with diversity, archive best valid, stop at iteration/evaluation/runtime/cancellation/stagnation limits, refine/rescore shortlisted results, rank/diversify. Prevent repeated edit loops with graph+layout cache. Return best available valid partial candidates on cancellation/budget exhaustion, explicit failure when none. Seed per task by stable task ID, deterministic result ordering even parallel; fixed environment+seed+evaluation budget reproducible; runtime-limited/cancelled runs not guaranteed reproducible. No wall-clock ordering used in deterministic mode.

| Preset | Suggested result count | Beam width | Iterations | Discrete eval budget |
|---|---:|---:|---:|---:|
| Quick | 5 | 3 | 5 | 100 |
| Standard | 20 | 8 | 20 | 1000 |
| Thorough | 50 | 20 | 50 | 5000 |
| Custom | user | user | user | user |

These are provisional search budgets; count initial generation and failed attempts, cap continuous sub-evaluations separately, enforce memory/time limits. Cache distance fields, hashes and scores; spatial indexing for collisions, coarse-to-fine scoring. Use bounded worker count, avoid BLAS/process oversubscription. Parallel evaluation independent of GUI; deterministic stable ordering. Profile before optimizing. Do not assume optional CP-SAT required.

## 10. Rendering and export

Maintain immutable sanitized molecule, ordered artistic coordinates, and separately generated conventional 2D coordinates. Attach custom RDKit Conformer (z=0, `Set3D(False)`); never call `Compute2DCoords` on stored art object. Keep copies for drawing/export. Use RDKit MolDraw2DSVG first, then safe deterministic custom extensions; standard vector scene for GUI and PNG rasterization via selected backend. Use explicit coordinate transform, aspect/padding, no independent stretch. Inspect output for clipping, overlaps and stereo. Never add wedge/dash or E/Z solely based on artistic geometry. Preserve explicitly provided stereo and display ambiguity correctly; M0 tests arbitrary distorted 2D and round trips.

- Atom display: `skeletal` standard; `condensed` use correct CH3/CH2/CH/NH/OH etc. labels from actual H count, charge and isotope as relevant; `expanded` materialize implicit and bracket explicit-count H using `Chem.AddHs` on copy, assign coordinates, draw every atom including carbon/H and each bond. Existing explicit isotope H preserved. Hydrogen-only collision refinement keeps heavy atoms fixed; warn about unavoidable crowding and enable zoom. Display does not change scores or heavy budget; separate explicit-H chemical export flag. Compare identity after removing only removable added H, preserving isotopes/stereo.
- Aromatic representation: Kekulé default; circle mode only suitable isolated aromatic rings, no misleading circle in arbitrary hexagon/fused system. Custom vector extension suppresses redundant internal double strokes while keeping true ring perimeter and attachments; validate aromaticity and circle placement in irregular geometry. Fallback to Kekulé with notice when unsuitable. Both are presentation only.
- Styling: black bonds/text on white, monochrome default. Element coloring, custom element/bond colors, white/black/transparent/custom background, font family (bundled licensed fonts and validated local choices), label sizes, line thickness, multiple-bond spacing, padding (initial 10%), optional title/formula/SMILES/metadata, no watermark. Sanitize text, no external resource references. SVG interaction variant uses stable atom/bond IDs and hit targets (no scripts embedded); clean artwork variant no interactive code or private source metadata unless opt-in. Source side-by-side, synced zoom, opacity overlay, error map. Display changes do not affect standardized scorer.
- Export SVG vector and PNG with exact pixel dimensions, physical inches/cm and DPI conversion `pixels=round(inches*dpi)` (cm/2.54), PNG physical DPI metadata, transparent alpha, preserve aspect with padding. Suggested 1024/2048/4096/8192 longest-side presets plus custom 300/600 DPI. Preflight memory/pixel cap (initial 100 MP), no allocation before bounds checks. No clipping at margins; print layout independent of scoring.
- Chemical formats: canonical isomeric SMILES (.smi, no coords), CXSMILES with layout coords, MOL V3000 default and V2000 option only if atom/bond counts/features representable (999 each max), SDF single/multiple records with candidate metadata, JSON versioned schema. Choose artistic/conventional coordinates and optional explicit H for chemical formats. Preserve identity, components and assigned/unspecified stereo. Round-trip with RDKit, compare coordinates by atom mapping, not index if reordered; provisional tolerances in exported coordinate units V2000 1e-4, V3000/CXSMILES 1e-5 (calibrate actual writer precision). Use separate ordered coordinate JSON as authoritative lossless numerical record. If target format cannot preserve identity/stereo with artistic coordinates, reject that export with explanation, offer safe conventional export plus artistic SVG/JSON. Do not silently degrade. Explicit H display/exports tested for isotope/stereo preservation. Individual, selected or all-candidate batch; deterministic safe filenames; manifest per item incl failures; no overwrite without explicit request. SDF may contain disconnected components within one record where permitted.

## 11. Projects, libraries and local storage

Portable ZIP-based project with versioned manifest, source image, geometry JSON, full immutable run history/config snapshots, candidates (ordered graph JSON, V3000 if lossless, coords, SMILES, scores, validation status, artwork previews), favorites, rendering presets and exact custom fragment/palette snapshots. Use hashes/checksums and stable IDs. Example:

```
manifest.json
source/input.svg
geometry/graph.json
runs/<run-id>/config.json
runs/<run-id>/candidates/<id>/{graph.json,coordinates.json,molecule.smi,molecule.mol,scores.json,artwork.svg}
libraries/{fragments,palettes}/...
ui/preferences.json
```

If MOL cannot represent artistic stereo, store safe conventional MOL plus explicit layout marker and authoritative ordered graph/coordinates. Archive reopen verifies identity and integrity; no need to regenerate, preserve history/favorites. Validate schema, explicit migrations for old supported versions; reject unknown newer versions. Atomic save via same-directory temporary file and replace, keep original until success. Manual save/Save As plus recovery snapshots at safe interval (initial 2 min and after run completion); never overwrite user project on autosave. Recent projects local, unsaved warning and recovery choice. Use platformdirs for global user fragment/palette/style libraries and cache, not package directory. Built-ins read-only, duplicate to edit; import/export individual/collections, delete custom entries, restore defaults without destructive silent deletes. Projects snapshot referenced versions, including builtin version/hash. Cache stage outputs keyed by source content, relevant config, algorithm/library version; invalidate downstream only. No unbounded cache; clean-up controls. Store local project paths only as needed; no telemetry.

Archive security: reject absolute/parent paths, duplicate entries, symlinks/device entries, encrypted or unsupported entries, excessive member count/compression ratio/declared and actual extracted size (initial 1 GiB uncompressed total), nested archives unless explicitly needed, malformed JSON. Validate manifest before extraction, stream bounded reads, avoid extraction entirely where possible. Never load pickle, executable config, unsafe YAML or arbitrary user-supplied RDKit binary. No filesystem paths accepted unchecked from GUI HTTP clients.

## 12. Public Python API and CLI

Python API exports `generate`, `preprocess_image`, `build_geometry_graph`, `generate_molecules`, `validate_molecule`, `score_candidate`, `rank_candidates`, `optimize_candidates`, `render_molecule`, `export_molecule`, `export_artwork`, `save_project`, `load_project` plus typed configs/models. High-level and stage APIs call same core. API returns structured result and diagnostics (typed errors for malformed input/config; infeasible generation is structured result with no valid candidates). Use optional progress callback and cancellation token, no stdout noise by default. Public docstrings, stable signatures and examples. `GenerationResult.best_candidate` returns best or None (document), no unchecked indexing. Representative intended usage:

```python
from dublbond import generate, export_artwork, export_molecule

result = generate(
    "butterfly.svg", mode="hybrid", palette="mixed_organic", num_candidates=20, seed=42
)
if result.best_candidate is not None:
    c = result.best_candidate
    print(c.canonical_smiles)
    export_artwork(c, "butterfly.svg")
    export_molecule(c, "butterfly.mol", layout="artistic")
```

CLI Typer commands: `generate IMAGE`, `batch INPUT_DIR`, `preprocess IMAGE`, `graph IMAGE_OR_GEOMETRY`, `render MOLECULE_OR_PROJECT`, `validate MOLECULE_OR_FRAGMENT`, `rerank PROJECT`, `fragments list/import/export/validate/delete`, `palettes list/import/export/validate/delete`, `export PROJECT`, `gui`, `doctor`, `version`. Provide `--config`, `--output`, `--debug`, `--seed`, `--mode`, `--palette`, `--max-atoms`, `--resolution`, `--connectivity`, `--candidates`, `--effort`, `--formats`, `--json` where relevant; help/examples; structured machine-readable summary to stdout in JSON mode, diagnostics stderr. No overwrite by default; explicit `--overwrite`. Batch stable input order, per-image isolated result, continue on item errors, report partial status and counts. Ctrl+C cancels and safely retains partial results where possible. Proposed exit codes 0 success, 1 failure/no valid candidates, 2 usage/config error, 3 partial batch/results, 130 interrupted; document exact semantics. `doctor` verifies installed libs/assets, supported environment and optional GUI, no external network required. Config exported by GUI usable in CLI/API without changes. Example:

```bash
dublbond generate butterfly.svg --mode hybrid --palette mixed-organic --max-atoms 250 --resolution 0.6 --connectivity prefer-connected --candidates 20 --effort standard --seed 42 --output results
dublbond batch input_images --config generation.yaml --output results
dublbond gui
```

## 13. GUI architecture and workflows

React + TypeScript strict, Vite, FastAPI/Uvicorn local same-origin backend, Ketcher Standalone (local Indigo WASM). Bundle frontend assets/fonts/icons and WASM; no CDN/telemetry/accounts. One active generation job, internal parallel workers using multiprocessing spawn-safe architecture (Windows and macOS), no Redis/Celery required. Core works without GUI imports. `dublbond gui` starts loopback server on available port, opens browser, prints local URL, clean shutdown and child cleanup; `--no-browser` optional. Single backend process managing one worker job with bounded internal executor, avoid nested process pools. Use polling with actual stage/evaluation counters, elapsed, best score, valid count, no fake ETA. Job states queued/running/cancelling/completed/partial/cancelled/failed; state transitions tested, partial results preserved, cancellation cooperative then bounded force termination if needed, clean temporary files. No silent overwrite of previous runs; snapshot input/config on start, immutable job result. Browser refresh can reconnect via job ID. Resource budget validation before launching.

### 13.1 Workspaces

| Workspace | Required behavior |
|---|---|
| Create/Open | Upload SVG/PNG/JPEG, open project archive, original bundled examples and real pregenerated outputs, recent projects |
| Prepare | Automatic preprocessing, optional threshold/polarity/tracing/detail/cleanup/gap settings, source/mask/skeleton/path previews, read-only graph inspector toggles endpoints/junctions/landmarks/cycles/bridges/symmetry; advanced importance overrides by ID |
| Generate | Basic mode, palette, resolution, connectivity, effort; advanced atom budget, count, seed, weights, crossing/bridge options, search controls; validate config and job progress/cancel |
| Candidates | Sort/filter by overall, visual, drawing, plausibility, count, connectivity, mode; favorites, select and compare, rerank/regenerate separately; retain prior runs |
| Viewer | Pan/zoom/fit, artistic vs conventional, skeletal/condensed/expanded, Kekulé/circle; click atom/bond IDs for element/index/charge/H/valence/hybridization/bond order/fragment/source geometry; side-by-side, synchronized zoom, overlays/error maps; copy SMILES/CXSMILES; read-only |
| Export | Style controls, preview, print dimensions/DPI, annotations, export format, individual/selected/all, save project and config |
| Fragments | Full graphical Ketcher editor, draw/import/edit atoms/bonds/stereo, define ports, reference geometry, validation/test assembly, save/duplicate/delete/import/export library |
| Palettes | Create/edit/duplicate allowed elements/bonds/charge/radical/ring rules and fragment weights/linear preference, validate conflicts, import/export |

Progressive disclosure basic controls by default, advanced expandable; keyboard access, useful error and empty states, readable layout on desktop browser, no placeholder or simulated generation. Show only overall validity and plausibility summary for chemistry reports; display ranking metrics and failure errors separately. Styling changes rerender only; weights rerank existing pool or explicit regenerate; generation settings invalidate chemistry onward; graph settings invalidate graph onward; preprocessing/source invalidate upstream. Preserve previous runs/favorites. Reuse same typed config throughout.

### 13.2 Graphical fragment editor contract

Integrate Ketcher React/core/standalone via local WASM service. M0 spike: create/import/edit/export MOL, stereo, stable atom mapping and local assets under blocked external network. Editor need not natively implement DUBLBond ports: application overlay/selection can define port on atom, direction vector/angle, allowable bond types, required vs optional, cap policy. Convert selected atoms and port metadata to mapped dummy-atom template with unique labels, preserve exact drawn coordinates or optionally standardize; test RDKit adapter and editor reimport. Handle atom reorder by explicit mapping or fail/reselect, never attach wrong atom. RDKit validates template and all declared cap/attachment cases; Ketcher is not authority. Show actionable errors and prevent invalid save. Custom library supports JSON/mapped SMILES/MOL import/export, search/categories/roles (junction/linker/ring/terminal), geometry flexibility, weights, palette membership, read-only builtins and duplicate. Test actual custom template used in generation, not just saving it. If standalone API cannot expose needed selection, develop tested local adapter/secondary port overlay tied to stable exported atom IDs; do not defer graphical editor from v1 without owner decision.

### 13.3 REST API

Version `/api/v1`, JSON DTOs with explicit schemas, same-origin authenticated session, standardized errors `{code,message,details}`. Candidate/geometry IDs scoped to project and run; no arbitrary filesystem operations. Initial routes (exact URL names may be refined consistently with docs/tests):

| Method | Route | Purpose |
|---|---|---|
| GET | /health | local readiness |
| POST | /projects | create |
| POST | /projects/import | bounded project upload |
| GET/PATCH | /projects/{id} | state/settings/favorites |
| POST | /projects/{id}/source | upload source |
| POST | /projects/{id}/preprocess | preprocess/graph |
| GET | /projects/{id}/geometry | graph + diagnostics |
| POST | /projects/{id}/generate | start job, return job ID |
| GET | /jobs/{id} | status/counters/result IDs |
| POST | /jobs/{id}/cancel | cancel |
| GET | /projects/{id}/candidates | run-scoped candidates |
| POST | /projects/{id}/rerank | weight update on existing pool |
| POST | /candidates/{id}/render | safe SVG/PNG |
| POST | /candidates/{id}/export | bounded download |
| POST | /projects/{id}/export | archive or batch download |
| GET/POST | /fragments, /palettes | list/create |
| PATCH/DELETE | /fragments/{id}, /palettes/{id} | edit/delete user items |
| POST | /fragments/validate, /palettes/validate | verify definitions |

Use 400/422 for invalid inputs, 404 missing scoped resource, 409 active job conflict, 413 oversize, clear errors; internal stack traces local debug only. Poll interval initially 500–1000 ms. FastAPI static compiled assets same origin. Browser file picker + download for project save/open (native arbitrary path not assumed); local recovery store via backend managed IDs. Project Save/Save As semantics documented for browser download behavior; do not expose arbitrary paths to HTTP API.

## 14. Security, privacy, performance and accessibility

Bind 127.0.0.1 only, validate Host (exact loopback/port) and Origin on state-changing requests, reject cross-origin requests/no permissive CORS, per-launch random session credential (bootstrap safely, no token in logs/referrer), CSRF protection where cookies used, restrictive CSP compatible with local WASM (no broad unsafe-inline/eval unless proven necessary and documented), no raw user SVG insertion, sanitize all display content and filenames. No external connections at runtime; test with network blocked except loopback. No shell evaluation, external file resolution, executable project config, unsafe YAML or pickled input. Resource limits enforced before parsing and during processing: 25 MiB input, 25 MP raster, 100 MP export, 1 GiB archive, bounded XML nodes/segments, graph size, atom count, candidates, evaluations, workers, job time; configurable safe ceilings documented after profiling. Custom fragment and config complexity also bounded. Handle malformed files, zip bombs, path traversal, DNS rebinding, oversized allocations, job denial-of-service, unexpected child failure. User may cancel and recover safe partial results. No user data sent externally; dependencies installed online unless user supplies wheelhouse, offline after install. Avoid private source data embedded in artwork by default. Keyboard accessible controls, proper labels, contrast and color-independent score/error interpretation. No claims of accessibility certification until tested.

## 15. Test and benchmark specification

Use pytest unit/integration/property/regression/security, Hypothesis for graph/chemical invariants, Vitest frontend, Playwright end-to-end. Add regression test for each discovered defect. Coverage goals branch: validation 95%, geometry/assembly/serialization 90%, preprocessing 85%, optimization/rendering 80%, Python overall 85%, frontend 75%. Aspirational until baseline measured; critical invariants required regardless. No vacuous property test: require success for known feasible generated graph families and separately assert failure or valid outputs for arbitrary/infeasible ones. Distinguish deterministic fixture tests from stochastic benchmark. No test that merely asserts candidate list can be empty on all inputs.

### 15.1 Original benchmark corpus

Create ~50 original SVG designs with a versioned manifest (ID, license/source, expected components/cycle rank/degree/landmarks where known, supported variants, difficulty and feasible constraints). Initial allocation: 10 basic, 15 complex topology, 10 symmetry, 10 recognizable art, 5 difficult. Generate clean PNG/JPEG at 256/512/1024/2048 longest side where applicable, varying stroke thickness, alpha/polarity, compression; label clean topology subset before testing. Include original line/circle/triangle/square/hexagon, curves, T/Y/X connected+independent, figure eight, parallel paths, six/eight-way junction, coincident overlap, near-touch, tiny isolated points, nested rings, small loop near junction, star, mountain, heart, butterfly, animal/face, typography as paths, clipping and transform/fallback cases. No third-party marks/art without license. Include negative security fixtures and infeasible constraints separately from success denominator. Hold out subset for calibration (e.g. 35 train/calibration, 15 evaluation) and avoid tuning against holdout. Bundle a subset and real generated example projects after successful M4/M6; no fake chemistry examples.

| Fixture | Graph expectation |
|---|---|
| open path | C=1, beta=0, two endpoints |
| closed loop | C=1, beta=1 |
| Y | C=1, beta=0, degree 3 |
| connected X | C=1, beta=0, degree 4 |
| independent X | C=2, beta=0 |
| figure eight connected | C=1, beta=2 |
| three distinct parallel paths | C=1, beta=2 |
| six-way | C=1, beta=0, degree 6 |
| near touching three paths | C=3, beta=0 |
| collinear overlaps | C=1, beta=0, dedup provenance |
| two eyes and open mouth | C=3, beta=2 |
| nested loops | C=2, beta=2 |

### 15.2 Required test families

- Preprocess: SVG transforms/arc/closed path/stroke vs contour/fallback, PNG/JPEG threshold and alpha/polarity, blank/corrupt/oversize, gap off/on, noise/point preservation, deterministic transforms, all canonical topology, no phantom intersections. Validate source graph remains unchanged by alternatives and bridge proposals.
- Chemistry: manually constructed paths, loop/parallel expansion, degree >4, branch preservation, fused rings, linear motif preference, budget infeasibility, all supported palettes/elements, intentional charged motifs/zwitterion, radicals on/off, custom ports, repeated fragments, capping, no dummy/query, stereo preservation, aromatic N, large macrocycles/polyynes/cumulenes accepted if valid. Reject pentavalent neutral C, trivalent neutral O, invalid Kekulé, duplicate/self-bond, out-of-palette, strict disconnected, oversize, malformed template. All successful outputs sanitize and round-trip, stable ID maps and finite coords.
- Scoring: identical max visual; displacement reduces similarity; missing stroke lowers recall; extra lowers precision; tiny protected feature omission detected; symmetry not applicable on asymmetric image; linear alkyne not punished as hidden saturated C; source transform fixed; connected window 3 (boundary, tie, outside); no display impact; rerank deterministic; optimization retains best; diversity retains distinct layouts, suppresses duplicates. Property tests nonnegative bounded scores, no NaN, failed edits leave parent untouched.
- Rendering/export: artistic/conventional independence, condensed and expanded H counts, isotope/stereo, coordinates fixed, circle fallback fused, transparency/font/color, no clipping, print DPI/size, CXSMILES atom mapping, MOL V2000/V3000 round-trip, stereo with unusual art, large structures, disconnected, safe export failure. Project reload exact identities/layouts/settings/history/favorites; schema migration and malicious archive tests.
- GUI: upload→prepare→generate→inspect→toggle H→rerank→style→export→save/reopen; cancel with partial results; custom Ketcher fragment draw/ports/save/use; palettes validation; read-only output; recover snapshot; batch CLI parity; offline browser and backend under network restriction. Test real installed wheel in clean environment without Node/compiler. Security: Host/Origin/CSRF, hostile SVG/ZIP, resource caps, safe paths, no network requests, no private metadata by default.

### 15.3 Benchmarks and gates

Run baseline direct, coordinate-refined direct, greedy, beam, hybrid+beam on same compatible fixtures/configs and hardware. Report per-image success/valid count, raw V/D/T/Y/C, total score, diversity, atom count, time, peak RSS, termination reason, seed, environment, versions and evaluation budget. Compare fixed scorer version, fixed canvas. Initial quantitative targets: 100% returned chemical validity/palette/atom budget/SMILES identity; 100% canonical SVG topology; >=95% clean raster topology within documented conditions; 100% basic feasible shapes; >=90% supported benchmark artwork with at least one valid result; reproducible fixed seed+budget within controlled version/platform; 100% offline workflow tests. Optimization median best score improves over baseline on held-out set; report cases that worsen and visual comparison. Evaluate representative side-by-side images with human judgments (owner review optional, do not fabricate ratings); if human evaluation unavailable, record pending calibration and actual artifacts. Runtime goals Quick <10s simple, Standard <60s moderate, Thorough <5 min moderate on documented reference desktop CPU; goals not measured, no promise. Profile and revise provisional thresholds with evidence; any unmet target recorded, no hidden exclusion or lowered acceptance. Mandatory correctness gates cannot be waived by agent; aspirational benchmark targets unmet require documented evidence/limitations and owner decision before public release where material.

## 16. Sequential implementation milestones

Each milestone includes a runnable deliverable, tests, evidence and local commit. Required gates are cumulative: run relevant new tests plus prior regression suite. Do not treat a file skeleton, mock, UI screenshot or code written but not executed as completion. Update `IMPLEMENTATION_STATUS.md` with actual commands/results and artifact paths. If platform CI cannot run in the current environment, mark external matrix pending, do not claim success.

### M0 — Repository initialization and feasibility studies

**Tasks:** Create packaging, license, README, source layout, versioned configs, Python and JS lockfiles, CI matrix Windows/Linux/macOS ARM64 × Python 3.12/3.13, lint/type/test scaffolding. Verify package imports and wheel availability. Prototype (in isolated `benchmarks/spikes/` or tests, with documented outcomes):
1. RDKit manual graph construction, custom conformer, stable ID mapping, mapped dummy assembly and cap policy, AddHs on unusual artistic coords, aromatic draw, identity+coordinate/stereo round trips for specified/unspecified stereo and disconnected graphs, including reordered SMILES/CXSMILES. Identify safe failure cases for export.
2. Safe SVG parser/render comparison: nested transforms, arcs, strokes, unsupported safe features and malicious files; resvg_py transparent PNG/font/size/limits/wheels. Select fallback backend if needed and document.
3. Ketcher offline minimal React app: bundle WASM/assets, draw/edit/import/export, identify selected atom across serialization, attach ports via metadata overlay, RDKit round trip. Block external network and verify. Establish supported React/Node versions. This is a spike, not production GUI.
4. Initial deterministic benchmark fixtures and schema sketches; CI and test command smoke tests. Verify dependency licenses; record actual environment and open issues in ADRs. Do not claim trademark clearance or PyPI ownership; owner decision before publishing.
**Gate:** Core imports and representative chemistry/render/fragment editor spikes produce actual outputs; dependency/build strategy documented, tests runnable, CI configured and available matrix results recorded. Unsupported required capability is blocked, investigate equivalent adapters before proceeding. No external publication.

### M1 — Scientific foundation and validation

**Tasks:** Implement configuration/schema versioning, exceptions, ordered graph/candidate models, stable IDs/transforms, molecular builder with RWMol and custom conformers, hard validation (including palette, identity, charges/radicals/stereo), structured errors, basic graph/candidate serialization. Create manually specified chemical fixtures and property generators; implement deterministic RNG and safe input data structures. Basic informational plausibility catalog may be added now or M5, no ranking weight. Separate template validation from final molecule validation.
**Gate:** Known feasible molecule fixtures succeed; invalid valence/charge/radical/dummy/query/stereo/budget/duplicate/self-bond examples reject; finite coordinates and stable ID mapping verified; round-trip graph equivalence; no GUI dependency. Record actual unit/property results.

### M2 — Direct molecular generation

**Tasks:** Implement manual MultiGraph fixtures, arc/landmark sampling, deterministic atom allocation, linear/zigzag baseline, loops, parallel edges, junction expansion, isolated features, valid carbon chemistry. Implement basic connectivity settings on manual graph; bridging suggestions if needed for fixtures. Store original graph/provenance. Add minimal simple SVG visual debugging for generated molecules.
**Gate:** Feasible path, circle, square, Y/X, high-degree, figure eight, parallel edges and disconnected fixtures return valid molecular graphs within constraints. Tests check topology preservation through contraction, no dummy/self/duplicate bonds, failure under impossible budget, seeded repeatability. Output real examples with SMILES and artistic SVG. Avoid claiming final linear-motif quality before M5.

### M3 — Image processing and geometry

**Tasks:** Build secure SVG native/fallback adapter, raster load/threshold/cleanup/thinning/contour, path extraction, transform, intersection classification and alternatives, MultiGraph, simplification, topology and regions, landmark/importance, reflection symmetry, candidate bridge proposals, debug outputs. Compare Skan vs custom traversal on clean raster topology. Create manifest and initial fixture generator for ~50 designs/raster variants. Implement source/geometry serialization and diagnostic rendering.
**Gate:** 100% canonical SVG topology fixtures, clean raster target >=95% documented subset or explicitly blocked/calibration pending with evidence; gap repair off, near-touch distinct; alternative crossings/bridges do not mutate original; transform equivalence; malicious/oversize inputs safely rejected; debug export real. No RDKit import in geometry/preprocessing.

### M4 — First end-to-end converter (early usable baseline)

**Tasks:** Orchestrate source→geometry→direct carbon generation→hard validation→artistic/conventional coordinates→basic SVG/PNG/SMILES/MOL/JSON. Basic Python API and `dublbond generate` CLI smoke. Provide at least line, heart, mountains, six-way, disconnected and butterfly example outputs. Save actual inputs, generated artifacts, metrics/status and configuration for comparison. Fix integration defects before adding fragments. Evaluate feasible baseline with hydrocarbon palette and supported image conditions.
**Gate:** Real supported SVG/PNG/JPEG produce sanitized molecules and artwork; standard file round trips; verify original layout visually and with numeric comparison; no mock outputs; known invalid configurations fail. Basic feasible fixture success 100%. Deliver reviewable samples and honest limitations. This is internal baseline, not full v1.

### M5 — Fragment library, palettes and three strategies

**Tasks:** Implement versioned curated library, port validation/assembly, custom imports, geometrical matching and alignment, linear motif preference, conventional and large ring handling, shared-edge/fused templates, junction alternatives, compatible bridging, outline/scaffold/hybrid, all four built-in palettes, custom restrictions, informational plausibility heuristic. Generate multiple valid candidates with reproducible differences. Include actual examples of custom fragment incorporated and non-C motifs. Evaluate atom allocation with fragments and alternatives. No global solver unless evidence requires; ADR if added.
**Gate:** All three modes produce feasible outputs; supported palette restrictions enforced; custom template correctly attaches, stereo and ID maps retained; all built-ins validate and have tested assembly/caps; bridge modes behave correctly; linear preference demonstrated on suitable paths, no artificial polyyne/cumulene caps; no score penalty by default for chemical plausibility. Candidate shortfalls explicit. Real examples and regression tests.

### M6 — Scoring, coordinate refinement and search

**Tasks:** Implement standardized renderer for metrics, multiscale distances/coverage, raw score reports, depiction quality, topology and symmetry, ranking/ties/connected shortlist, coordinate refinement, local edit operators, greedy baseline, beam, budget/cancellation, cache and diversity. Implement Quick/Standard/Thorough/Custom. Benchmark against M4 baseline, holdout and calibration split, save artifacts/metrics. Profile and tune provisional weights/tolerances only as permitted; confirmed top-level defaults unchanged. Expose rerank/regenerate.
**Gate:** Metric fixtures behave as specified, scores bounded, deterministic fixed seed/evaluation budget, valid-only outputs, improvement median on held-out feasible examples or documented blocker, protected landmarks respected, score never worsens from accepted refinement, candidate diversity meaningful, 3-point connected rule exact, partial/cancel results valid. Report measured runtime/RSS and gaps; no fabricated human judgments.

### M7 — Complete rendering and export

**Tasks:** Build separate art/conventional layouts, skeletal/condensed/fully expanded (H-only refinement), aromatic circles with fallback, color/font/padding/annotation controls, safe vector rendering, interactive SVG IDs, overlay/error-map artifacts, high-resolution PNG/physical DPI, SMILES/CXSMILES/MOL/SDF/JSON exports, selected/batch export and round-trip checks. Separate user display renderer from scoring. Add visual regressions (tolerant across platforms/fonts; assert geometry/chemical semantics independently).
**Gate:** All seven formats work on supported structures, V3000 default and safe V2000 limits, arbitrary coordinate and stereo round-trip verified or explicit safe failure, full H display correct count and unchanged heavy coordinates, transparency and DPI correct, no clipping for test corpus, settings do not change identity/rank, batch item failures reported. Real export files inspectable.

### M8 — Full API, CLI, projects and libraries

**Tasks:** Finalize public APIs and Typer commands, config import/export, batch and stage commands, doctor/version, stable error codes, cancellation/progress; archive format, atomic save/load, migration, global reusable fragment/palette/preset libraries, snapshots/recovery, history/favorites. Implement stage cache keys and invalidation. Write API/CLI examples and docs. Build/test core install without GUI.
**Gate:** Equivalent core API/CLI outputs under same seed/config, all commands documented and exercised, full project reopening preserves all saved state, malformed/hostile archive/config rejected, library edits do not corrupt saved projects, no GUI imports on core path, batch partial outcomes correct. Test wheel core install.

### M9 — Complete local GUI

**Tasks:** FastAPI routes/security, worker job manager, React workspace shell and advanced panels, source/project workflows, preparation inspector, generation jobs, gallery/filter/favorites/rerank, interactive viewer/overlay/H/aromatic controls, Ketcher full fragment editor + tested port adapter, palette editor, render/export, history/recovery and precompiled assets. Include real bundled examples. Integrate config/REST types with core. Frontend tests, Playwright full workflows, keyboard/contrast checks, cancel/worker crash recovery, no external network. Implement single active job and bounded internal parallelism.
**Gate:** End-to-end workflows §13 and §15 pass with real engine, custom graphical fragment is created and used in a valid molecule, display toggles preserve identity, progress/cancel/partial/history/reopen work, one active job enforced, security checks pass, GUI launches via CLI from installed wheel without Node/compiler and external network. No simulated progress or static fake candidates.

### M10 — Integration, security, cross-platform release candidate

**Tasks:** Run full regression/property/security/GUI matrix and benchmark corpus; verify on Windows/Linux/ARM macOS and both Python versions, actual wheel and sdist builds and fresh pip installs. Test no network at runtime, core-only and GUI extra. Audit dependencies/licenses, build artifacts/hash, docs/readme examples, API reference, algorithm assumptions, limitations, CONTRIBUTING/SECURITY/notices/changelog, version/migration. Prepare owner-reviewed GitHub/PyPI publication checklist, optional TestPyPI and trusted publishing config disabled until authorized. Check project name availability and employer/IP obligations with owner; do not claim legal clearance. Record release artifacts and all failures/pending CI.
**Gate:** All confirmed v1 features implemented and mandatory invariants/tests pass; benchmark results and performance/quality deviations documented, supported install matrix verified, no unresolved critical security/identity issues; release candidate built and documented. If owner review or external CI not available, report candidate status honestly and mark release gate pending. Do not publish, push, tag or upload without owner permission.

## 17. Continuous integration, distribution and documentation

GitHub Actions from M0: core unit/integration/property tests for Python 3.12/3.13 on Windows x64, Linux x64 and Apple Silicon macOS (verify actual ARM runner); lint/type checks; frontend lint/type/unit/build and Playwright relevant PRs; full benchmarks and security audits scheduled/manual; wheel/sdist install smoke and offline workflows before release. Use lockfiles, cache safely, avoid expensive full corpus every docs change. Do not embed secrets; minimal permissions; owner-gated release workflow, no automatic publishing. Include generated frontend files in release build via reproducible script, verify packaged asset paths. TestPyPI and PyPI trusted publishing only after owner authorization. Keep build tooling separate from end-user runtime. SemVer target 1.0.0, pre-release versions as needed. All public APIs, config schema, CLI exit codes, supported formats/limits and platform dependencies documented. Provide algorithm derivations, examples, known limitations and explicit distinction between valence validity and stability/3D shape. README quickstart:

```bash
# Intended commands once published; not yet available
pip install dublbond
pip install 'dublbond[gui]'
dublbond gui
```

## 18. Risk register and feasibility checkpoints

| Risk | Mitigation / milestone |
|---|---|
| Arbitrary shape vs readable skeletal notation | Linear motifs, labels, bounded refinement, drawing metric, conventional view, explicit limits; M2/M5/M6 |
| Raster topology ambiguity, tiny loops and crossings | Benchmark Skan/custom, preserve alternatives, topology checks, diagnostic reports; M3 |
| Fragment fitting/port assignment globally inconsistent | Bounded alternatives/backtracking, tested local assembly, direct fallback; M5 |
| Incorrect stereo inferred on export | Ordered graph authoritative, test arbitrary art + stereo in M0/M7, safe failure and conventional fallback |
| Crowded H labels and aromatic circles | Fixed heavy coords, H-only optimization, appropriate circle fallback; M7 |
| Search explosion/large structures | Explicit budgets/cancellation, caching, profiling, partial valid results; M6/M9 |
| Scoring does not match human aesthetic | Held-out benchmark, real visual examples, calibration, no fabricated ratings; M6/M10 |
| Offline Ketcher attachment mapping | Early spike and stable mapping/overlay adapter; M0/M9 |
| Native dependency or frontend wheel incompatibility | Matrix wheel feasibility, installed-artifact tests; M0/M10 |
| Malicious images/project/localhost requests | Layered preflight and bounded parsing, session/host/origin protections, tests; all milestones |
| Name/legal/IP | Owner verifies name, licenses, employment/IP policies before publication; M10 |

## 19. Future scope (explicitly excluded from v1)

Molecular mosaic/lattice filling, full-color/photo preprocessing, rotational/arbitrary-axis symmetry and repeated local motif detection, interactive topology editing, direct generated molecule editing/rescoring, sequence-defined peptide generation, 3D ETKDG/force-field validation and viewer, synthetic accessibility, ML/neural generation, standalone installers, public hosted service, PDF output. Preserve extension interfaces but do not spend v1 effort implementing these unless owner revises scope.

## 20. Reference resources and research basis

These are starting references, not a claim that any one library implements DUBLBond. Check exact installed-version APIs during M0 and document verified use. The proposed combination of geometry matching, valid molecular graph generation and artwork optimization is the project contribution; no exhaustive novelty or patent search has been performed.

- RDKit: [installation and wheels](https://pypi.org/project/rdkit/), [RDKit Book (sanitization, aromaticity, CXSMILES)](https://www.rdkit.org/docs/RDKit_Book.html), [Python guide](https://www.rdkit.org/docs/GettingStartedInPython.html), [drawing API](https://www.rdkit.org/docs/source/rdkit.Chem.Draw.rdMolDraw2D.html), [molecular operations](https://www.rdkit.org/docs/source/rdkit.Chem.rdmolops.html), [file API](https://www.rdkit.org/docs/source/rdkit.Chem.rdmolfiles.html), [ring templates](https://github.com/rdkit/molecular_templates), [BRICS](https://www.rdkit.org/docs/source/rdkit.Chem.BRICS.html).
- Geometry/image: [NetworkX MultiGraph](https://networkx.org/documentation/stable/reference/classes/multigraph.html), [Shapely STRtree](https://shapely.readthedocs.io/en/stable/strtree.html), [scikit-image morphology](https://scikit-image.org/docs/stable/api/skimage.morphology.html), [filters](https://scikit-image.org/docs/stable/api/skimage.filters.html), [Skan](https://skeleton-analysis.org/), [svgelements](https://github.com/meerk40t/svgelements), [svgpathtools](https://github.com/mathandy/svgpathtools), [SVG 2 specification](https://www.w3.org/TR/SVG2/), [resvg_py](https://resvg-py.readthedocs.io/en/latest/), [CairoSVG](https://cairosvg.org/documentation/).
- Numerical/search: [SciPy cKDTree](https://docs.scipy.org/doc/scipy/reference/generated/scipy.spatial.cKDTree.html), [distance transform](https://docs.scipy.org/doc/scipy/reference/generated/scipy.ndimage.distance_transform_edt.html), [least_squares](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.least_squares.html), [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_solver/) (optional).
- Chemical art/drawing: [NanoPutians](https://doi.org/10.1021/jo0349227), [IUPAC graphical representation standards](https://doi.org/10.1351/pac200880020277), [MolScribe](https://github.com/thomas0809/MolScribe) (recognition, not arbitrary image generation), [DECIMER](https://github.com/Steinbeck-Lab/DECIMER.ai) (recognition), [ImagiChem](https://github.com/rocco-b/ImagiChem) (image-conditioned molecular generation, distinct objective), [Chem.mol-PixelArt](https://github.com/Benzyl-titanium/Chem.mol-PixelArt) (pixel art). Prior art inspiration only; no need to embed external models or datasets.
- GUI: [Ketcher](https://github.com/epam/ketcher), [Ketcher API](https://github.com/epam/ketcher/blob/master/documentation/api.md), [React integration](https://github.com/epam/ketcher/blob/master/packages/ketcher-react/README.md), [FastAPI](https://fastapi.tiangolo.com/), [Vite](https://vite.dev/), [multiprocessing](https://docs.python.org/3/library/multiprocessing.html), [Playwright](https://playwright.dev/), [Typer](https://typer.tiangolo.com/).
- Packaging/testing: [uv](https://docs.astral.sh/uv/), [Hatchling](https://hatch.pypa.io/), [Python packaging](https://packaging.python.org/), [Hypothesis](https://hypothesis.readthedocs.io/), [platformdirs](https://platformdirs.readthedocs.io/), [GitHub Actions](https://docs.github.com/en/actions), [PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/), [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0).

## 21. Definition of done

A v1 release candidate is complete only when a fresh user can install the supported core/GUI package, run offline, upload a supported line drawing, generate and compare real chemically valid molecular artwork with the approved options, use the graphical custom fragment editor, inspect and expand hydrogens, export supported chemical/art formats, reopen complete projects, and reproduce configurations in Python/CLI. All hard validity/security invariants must be demonstrated by executed tests. The status tracker must accurately reflect evidence and outstanding benchmark/platform/release issues. A user-facing score is not a promise of molecular stability. No public publication without explicit owner authorization.
