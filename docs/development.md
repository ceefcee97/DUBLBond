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
