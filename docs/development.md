# Development

## Setup

Use Python 3.12 and Node.js 22. From the repository root, create and activate
a virtual environment, then install the two Python packages in editable mode
and the web dependencies from the lockfile.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
make setup
cp .env.example .env
```

The Python services use a `src/` layout. Declare runtime dependencies and
`dev` extras in each service's PEP 621 `pyproject.toml`. Use pip for Python
environment management. When pinning an image build in a future change,
generate a `requirements.lock` with `pip freeze` in a clean, service-specific
environment. Keep training and export dependencies under `research/`.
[Service startup](deployment.md)

Use `ingest` to inspect camera capture and `track` to inspect tracking and
analytics. Start Triton before running `track`.

```sh
python -m visionguard_ai ingest --source 0 --show
python -m visionguard_ai track --camera 1:gate:0 --show
```

## Conventions

| Item | Convention |
|---|---|
| Service folders and docs | kebab-case, for example `ai-engine/` and `data-flow.md` |
| Python modules and packages | snake_case, for example `frame_buffer.py` |
| Python classes and constants | PascalCase classes and UPPER_SNAKE_CASE constants |
| Environment variables | UPPER_SNAKE_CASE. Use `VG_` for AI and keep the API's existing Compose names. |
| React components and hooks | PascalCase components and `useXxx` hooks |
| Alembic revisions | `YYYYMMDD_NNNN_description.py` |
| Tests | `test_<behavior>_<condition>` |

- Use absolute Python imports and install packages in editable mode. Keep the
  API and AI runtime independent and exchange event contracts over HTTP.
- Validate environment configuration in `Settings` at the service entry
  point and pass operational values to consumers. Use
  `logging.getLogger(__name__)` and include camera IDs where available.
- Write new comments, docstrings, log messages and guides in English. Add
  type hints to public functions.
- Use Conventional Commits and branches such as `feat/...`, `fix/...`,
  `refactor/...` and `docs/...`. Commit file moves separately from logic
  changes. Record releases in the changelog.
- Keep large models, captures, build outputs and local credentials out of Git.

## Checks

```sh
make lint
make format
make test-unit
make test
(cd services/ai-engine && python -m mypy src)
(cd services/api && python -m mypy src)
npm --prefix services/web run build
```

Ruff applies E, F, I, B, UP and SIM checks with a 100-character line length.
Run the configured pre-commit hooks from the repository root if pre-commit
is installed.

Unit tests use fakes for external services. AI integration tests exercise
pipeline components with synthetic frames and fake inference or delivery.
API integration tests run against in-memory SQLite with test database
dependencies and use the engine's event classes to verify payload
compatibility. CI additionally applies Alembic migrations to PostgreSQL 16.
The web job runs Oxlint and the TypeScript/Vite build.

Update the matching docs and tests when changing API contracts, model
interfaces, environment variables or database migrations.
