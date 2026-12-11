# Development

Use the committed uv and npm lockfiles. Run tests from the repository root unless a command specifies otherwise. Generated benchmark artifacts stay under `benchmarks/artifacts/`. Record release and benchmark evidence in `IMPLEMENTATION_STATUS.md` and work sessions in `WORK_LOG.md`.

## Python

```sh
uv sync --locked --extra gui
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy src/dublbond
uv build
```

## Frontend feasibility spike

```sh
cd frontend
npm ci
npm run typecheck
npm run lint
npm run test
npm run build
npx playwright install chromium
npm run test:e2e
```

## Bundle and exercise the offline GUI

Run `npm --prefix frontend ci` and `npm --prefix frontend run build`. Then run `uv run python scripts/bundle_frontend.py` and `uv build` from the root. The source distribution carries the compiled assets, and rebuilding a wheel from it requires only Python build tools.

Run `npm --prefix frontend run test:gui` after installing Chromium for Playwright and syncing the GUI extra. The tests restrict Chromium to the loopback service and check the actual engine and graphical editor. Set `DUBLBOND_TEST_PACKAGED=1` and `DUBLBOND_GUI_COMMAND` to an installed `dublbond gui --no-browser --port 4318` command to exercise the distribution.
