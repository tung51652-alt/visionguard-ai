FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY services/api/pyproject.toml ./
COPY services/api/src ./src
RUN pip install --no-cache-dir .

COPY services/api/alembic.ini ./alembic.ini
COPY services/api/migrations ./migrations

CMD ["sh", "-c", "alembic upgrade head && uvicorn visionguard_api.main:app --host 0.0.0.0 --port 8080"]
