"""arq worker: skanlarni fon rejimida qayta ishlaydi.

Ishga tushirish: arq backend.workers.tasks.WorkerSettings
Masshtablash: docker compose up -d --scale worker=4
"""
from __future__ import annotations

import logging
import uuid

from arq.connections import RedisSettings

from backend.core.config import get_settings
from backend.core.db import get_sessionmaker
from backend.core.logging import setup_logging
from backend.services import scans as scan_svc

log = logging.getLogger("worker")


async def process_scan(ctx: dict, scan_id: str) -> str:
    async with get_sessionmaker()() as session:
        await scan_svc.process_scan(session, uuid.UUID(scan_id))
    return "ok"


async def startup(ctx: dict) -> None:
    setup_logging(get_settings().log_level)
    log.info("worker_started")


class WorkerSettings:
    functions = [process_scan]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 2            # bir jarayonda 2 ta parallel skan (CPU bog'liq); jarayonlar --scale bilan ko'paytiriladi
    job_timeout = 120
    max_tries = 3
    keep_result = 600
