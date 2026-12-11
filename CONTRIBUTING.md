# Contributing

Read [the implementation plan](PLAN.md) and [development guide](docs/development.md) before making a change. Use original or appropriately licensed art and fixtures. Keep changes within one milestone or well-defined repair.

Add a regression case for scientific or workflow defects. Check that graph identities round-trip through the requested formats, and record failures as well as successes. Run Ruff, mypy, pytest, and the frontend checks for changes that affect the GUI. When changing packaging, exercise the installed wheel in a fresh environment.

Record meaningful design choices under `docs/decisions/`. Release and publication decisions belong to the owner.
