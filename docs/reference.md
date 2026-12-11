# Python and command-line reference

## Python API

```python
from pathlib import Path

from dublbond import (
    export_artwork,
    export_molecule,
    generate,
    load_config,
    new_project,
    save_project,
)

settings = load_config("generation: {mode: outline, random_seed: 42}")
source = "drawing.svg"
result = generate(source, config=settings)
if result.best_candidate is not None:
    candidate = result.best_candidate
    print(candidate.molecule.report.canonical_smiles)
    export_artwork(candidate, "artwork.svg")
    export_molecule(candidate, "structure.mol", layout="conventional")
    save_project(new_project(Path(source).read_bytes(), result), Path("drawing.dublbond"))
```

`generate` accepts a path or image bytes. It returns the validated candidates, normalized paths, ordered source graph, exact configuration, search diagnostics, and palette and fragment snapshots. A result can be completed, partial, or infeasible. An optional cancellation callback runs between bounded trials. A progress callback receives the completed discrete attempt count and its limit. Supply a `PreparationCache` when reusing a source/configuration in one process.

`preprocess_image` and `build_geometry_graph` expose the earlier stages. `validate_molecule`, `score_candidate`, `optimize_candidates`, `rank_candidates`, and `rerank_candidates` expose chemistry and search. `render_molecule`, `export_artwork`, `export_molecule`, and `export_batch` handle display and exchange. `new_project`, `save_project`, and `load_project` retain run provenance.

## CLI

Run `dublbond --help` for commands and `dublbond COMMAND --help` for arguments. For a workflow with reusable settings, see [Projects and local libraries](projects.md).

| Command | Purpose |
| --- | --- |
| `doctor`, `version` | Check the installed runtime or show its version |
| `preprocess`, `graph` | Inspect traced paths and normalized source geometry |
| `generate` | Generate, render, and export a validated candidate |
| `render`, `export` | Render or serialize a structure from an existing project or chemical input |
| `batch` | Process several inputs and record each outcome |
| `fragments`, `palettes`, `presets` | Manage reusable local definitions |
| `gui` | Start the offline graphical workspaces |

## Data and coordinates

The project uses version 1 schemas for JSON/YAML configuration, ordered graphs, local library entries, and project archives. Geometry is normalized with a reversible frame, keeping a persistent source coordinate system independent from the molecule. The graph stores ordered stable atom and bond IDs. The artwork uses separate artistic or conventional coordinates and may add display hydrogens on a copy. SMILES and the round-trip export checks are based on sanitized RDKit identity.
