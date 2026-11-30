"""Periodic violation-retention cleanup."""

import asyncio
import logging

from visionguard_api.core.config import settings
from visionguard_api.db.session import SessionLocal
from visionguard_api.services.retention_service import retention_service

logger = logging.getLogger(__name__)


async def _retention_loop() -> None:
    while True:
        db = SessionLocal()
        try:
            result = retention_service.cleanup(
                db,
                retention_days=settings.VIOLATION_RETENTION_DAYS,
                max_violations=settings.VIOLATION_MAX_COUNT,
                keep_violations=settings.VIOLATION_KEEP_COUNT,
            )
            if result["age_deleted"] or result["capacity_deleted"]:
                logger.info("Violation retention cleanup: %s", result)
        except Exception:
            logger.exception("Violation retention cleanup failed")
        finally:
            db.close()
        await asyncio.sleep(settings.VIOLATION_RETENTION_INTERVAL_SECONDS)
