# DUBLBond

In development. Turn line art into RDKit-validated molecular graphs and separate artistic depictions. Artistic coordinates describe a drawing. Experimental stability of compounds and physical conformations are outside the project scope.

See the [Python and command-line reference](docs/reference.md) and [release verification](docs/release.md) for usage, benchmark results, and platform status.

## Try the local baseline

From this checkout:

```sh
uv sync --locked
uv run dublbond generate drawing.svg --output results --formats svg,png,mol,smiles,json
```

The current converter takes SVG, PNG, or JPEG line art and generates validated molecular candidates in outline, scaffold, or hybrid mode. It supplies four palette presets and accepts custom fragments through the Python API. The CLI writes the selected candidate as SVG and PNG artwork, identity-checked V3000 MOL, canonical SMILES, and ordered graph JSON. To choose a different output folder or run configuration, use `dublbond generate --help`. For raster and geometry diagnostics, pass `--debug`.

```python
from dublbond import export_artwork, generate

result = generate("drawing.svg")
if result.best_candidate is not None:
    export_artwork(result.best_candidate, "drawing.svg.out.svg")
```

## Graphical application

Use a wheel with the compiled frontend and install its GUI extra. See the [local application guide](docs/gui.md) for launching, recovery, custom fragments, and batch exports.

Open the bundled butterfly example to preview the traced drawing and see what each generation setting controls.

![The DUBLBond preparation screen showing the traced butterfly and the settings guide](docs/images/butterfly-prepare.png)

Compare two RDKit-validated molecule candidates generated from the same drawing.

![The DUBLBond candidate gallery showing two butterfly-shaped molecule drawings side by side](docs/images/butterfly-candidates.png)

## Development

DUBLBond targets Python 3.12 and 3.13 on Windows x64, Linux x64, and Apple Silicon macOS. The Python environment uses uv. Frontend development uses Node 24 and npm.

```sh
uv sync --locked --extra gui
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy src/dublbond
npm --prefix frontend ci
npm --prefix frontend run build
uv run python scripts/bundle_frontend.py
uv build
```

See [Development](docs/development.md) for the verification commands and feasibility studies.

## License

DUBLBond is licensed under [Apache-2.0](licenses/LICENSE). See the [third-party notices](licenses/THIRD_PARTY_NOTICES.md) for bundled dependencies.
