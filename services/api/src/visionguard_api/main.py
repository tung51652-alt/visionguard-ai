"""FastAPI Layer 4 API and event gateway."""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from visionguard_api.api.v1.api import api_router
from visionguard_api.core.config import settings
from visionguard_api.db.session import engine
from visionguard_api.realtime.ws import alerts_endpoint, camera_frames_endpoint
from visionguard_api.workers.retention import _retention_loop


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(_retention_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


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
async def websocket_camera_frames(
    websocket: WebSocket, camera_id: int, overlay: bool = True
):
    await camera_frames_endpoint(websocket, camera_id, overlay)
