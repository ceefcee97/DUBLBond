# 0001. Local build and editor feasibility

Date 2026-12-10

## Context

The project needs independently installable Python core and GUI dependencies, plus a locally compiled fragment editor that can retain an exact selection across molecular serialization.

## Decision

Use Hatchling and a universal uv lock for Python. Use npm with a checked-in npm lock and Node 24 for development. Use the pinned M0 Ketcher Standalone package, which includes the Indigo WebAssembly payload. The Vite spike build stays separate from the M0 Python wheel. M9 will verify a reproducible bundle in a wheel and record its bundled licenses and notices.

Ketcher declares support for React 19, but its transitive `miew-react` package requires React 18. Use React 18.3.1, and resolve the browser implementation of Node's `events` API in Vite. The npm tool was unavailable on the default PATH. A checksum-verified npm 11.17.0 unpacked under `.tooling/` ran the existing npm commands without a system install.

Clone the editor structure with its atom-ID mapping before port export. Assign a unique atom map on the copy and store port settings alongside it. Verify the map using RDKit after any serialization boundary. The prototype covers one optional single-bond port and an implicit hydrogen cap. M9 still needs editing and validation for the entire port contract.

## Evidence

- Windows x64 used Python 3.12.14 and 3.13.5 with uv 0.12.13. Binary-only resolution of the exported lock succeeded across the six supported combinations, including a Linux manylinux 2.28 target. Actual Linux and Apple Silicon runs are pending.
- With browser DNS restricted and off-origin requests blocked, the built editor exported a V3000 file. RDKit mapped the exported oxygen from atom index 2 to atom index 0 after reordering, assembled `CCOC`, and restored `CCO` with the cap. Ketcher reimported the mapped oxygen and preserved the specified tetrahedral example across MOL export/import. Versioned browser tests regenerate these checks.
- The Vite build reports a large JavaScript chunk because the default Standalone path embeds Indigo. Evaluate the separate WASM asset entry point and usable caching at M9. The observed npm deprecation notices for `deep-diff` and `glob` remain items for the release dependency review.
