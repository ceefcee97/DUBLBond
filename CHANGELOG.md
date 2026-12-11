# Changelog

## 1.0.0rc1 — local prerelease

- Converts SVG, PNG, and JPEG line art into RDKit-validated molecular graphs and independent artwork.
- Provides outline, scaffold, and hybrid modes, bounded seeded optimization, four built-in palettes, and custom fragments.
- Exports SVG, PNG, MOL, SDF, SMILES, CXSMILES, and ordered graph JSON. The export checks preserve chemical identity, including specified stereochemistry.
- Saves portable project archives with configuration, run history, favorites, and embedded library definitions.
- Includes a CLI, Python API, and offline GUI with a Ketcher editor, interactive viewer, and cancellable generation.
- Keeps v1 project, configuration, and library schema versions. Existing v1 archives reopen directly. The stored software version remains part of the run's provenance.

See [release verification](docs/release.md) for evidence and gates that remain open.
