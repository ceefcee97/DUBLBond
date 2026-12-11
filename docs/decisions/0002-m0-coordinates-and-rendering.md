# 0002. Ordered molecular data and safe drawing exports

Date 2026-12-10

## Context

RDKit stores coordinates by atom index. Canonical serialization can change order. MOL readers can also derive double-bond stereochemistry from drawing coordinates.

## Decision

Use an ordered graph with persistent atom and bond IDs, explicit stereo references, and separate ordered artistic coordinates. Each serialized domain object starts with `schema_version: 1`. Keep chemistry identity and coordinate integrity independently verifiable. Use a map or explicit order to associate exported coordinates with atom IDs. Accept a chemical export only after checking stereochemical identity and coordinate fidelity. Offer conventional coordinates if an artistic MOL would change the specified molecule.

Use defusedxml preflight before either SVG backend. Use svgelements for supported geometry and resvg-py for bounded fallback rendering. Configure the font explicitly for reproducible text. The spike handles its tested subset of SVG; M3 will extend the safety and fidelity tests before enabling broader input.

## Evidence

- RDKit 2026.09.3 reordered O–C–C to C–C–O in CXSMILES while preserving the stable-ID coordinates. For the intentionally distorted specified alkene, both MOL formats read back the opposite stereoisomer. The same case retained identity through artistic CXSMILES and conventional MOL. The spike emitted only the safe variants and kept the rejection results in `benchmarks/artifacts/m0/chemistry/chemistry.json`.
- All six explicit hydrogens appeared in SVG while heavy coordinates stayed fixed. The aromatic rendering and graph attachment fixtures generated actual output.
- resvg-py 0.5.0 matched the sample arc and stroke under nested transforms and rendered the clipped dash fallback with transparency. With system fonts disabled, text was transparent until the explicit local Arial file was supplied. The study did not distribute that font. Raster reports and PNGs appear in `benchmarks/artifacts/m0/svg/`.
- The initial fixture generator emits an Apache-2.0 manifest with independent calibration and holdout IDs. The full corpus and exact topology verification begin in M3.
