# VisionGuard API

FastAPI receives camera events, manages users, cameras and zones, and serves
the dashboard over REST and WebSocket. It stores metadata in PostgreSQL and
signs evidence upload and download URLs for local disk or Azure Blob Storage.

From the repository root, activate a Python 3.12 environment and start
PostgreSQL. Set `DATABASE_URL` when using a database other than the local
default. Apply migrations before starting the server.

```sh
python -m pip install -e 'services/api[dev]'
python -m alembic -c services/api/alembic.ini upgrade head
python -m uvicorn visionguard_api.main:app --port 8080
```

The API reads `.env` from the working directory. `JWT_SECRET` signs user
tokens and `AI_SERVICE_TOKEN` authenticates the engine. Set
`EVIDENCE_STORAGE=local` to store evidence on disk, or configure
`AZURE_STORAGE_*` for Azure Blob Storage. `VIOLATION_*` controls retention.
The database and Compose variable names are listed in the root example.
[Full settings example](../../.env.example)

```sh
(cd services/api && python -m pytest)
(cd services/api && python -m pytest tests/unit)
```

Integration tests use SQLite fixtures and the engine's wire event classes
from the checkout. CI also runs the migrations against PostgreSQL 16.

[API routes](../../docs/api.md) · [Deployment](../../docs/deployment.md)
