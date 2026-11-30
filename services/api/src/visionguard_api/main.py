"""FastAPI Layer 4 API and event gateway."""

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from visionguard_api.api.v1.api import api_router
from visionguard_api.core.config import settings
from visionguard_api.db.session import SessionLocal, engine
from visionguard_api.realtime.ws import alerts_endpoint, camera_frames_endpoint
from visionguard_api.services.demo_seed import seed_demo_user
from visionguard_api.workers.retention import _retention_loop


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.DEMO_SEED_USER:
        if not settings.DEMO_USER_EMAIL or settings.DEMO_USER_PASSWORD is None:
            raise ValueError("Demo seeding requires DEMO_USER_EMAIL and DEMO_USER_PASSWORD")
        with SessionLocal() as db:
            seed_demo_user(
                db, settings.DEMO_USER_EMAIL, settings.DEMO_USER_PASSWORD.get_secret_value()
            )
    task = asyncio.create_task(_retention_loop())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/health", tags=["Health"])
def health():
    return {"status": "ok", "project": settings.PROJECT_NAME, "version": settings.VERSION}


@app.get("/health/ready", tags=["Health"])
def readiness():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ready", "database": "ready"}


@app.websocket("/ws/alerts")
async def websocket_alerts(websocket: WebSocket):
    await alerts_endpoint(websocket)


@app.websocket("/ws/cameras/{camera_id}")
async def websocket_camera_frames(websocket: WebSocket, camera_id: int, overlay: bool = True):
    await camera_frames_endpoint(websocket, camera_id, overlay)
