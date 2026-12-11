# DUBLBond

DUBLBond is in development. Its goal is to turn line art into RDKit-validated molecular graphs and separate artistic depictions. Artistic coordinates describe a drawing. Experimental stability and physical conformations are outside the project scope.

See [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) for verified behavior and open milestones. See [PLAN.md](PLAN.md) for the product specification.

## Development

DUBLBond targets Python 3.12 and 3.13 on Windows x64, Linux x64, and Apple Silicon macOS. The Python environment uses uv. Frontend development uses Node 24 and npm.

```sh
uv sync --locked --extra gui
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy src/dublbond
uv build
```

See [Development](docs/development.md) for the verification commands and feasibility studies.
