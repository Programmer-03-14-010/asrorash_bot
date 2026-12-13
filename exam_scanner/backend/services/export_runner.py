"""Eksport fayllarini yaratish va tarixga (test_result_files) yozish. API va bot ikkalasi ishlatadi."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings
from backend.models import Exam, TestResultFile
from backend.services import rasch_svc
from backend.services import exports as ex
from backend.services import scans as scan_svc

KINDS = ("xlsx", "csv", "pdf")


async def build_context(session: AsyncSession, exam: Exam):
    await rasch_svc.ensure_fresh(session, exam)
    rows, _, summary = await scan_svc.build_result_rows(session, exam)
    run = await rasch_svc.latest_run(session, exam.id)
    if run:
        summary = {**summary, "rasch_items": run["items"], "rasch_reliability": run["reliability"]}
    title = f"Test {exam.public_code}" + (f" — {exam.name}" if exam.name else "")
    return rows, summary, title


async def create_export(session: AsyncSession, *, exam: Exam, kind: str, admin_tg: int, settings: Settings, ctx) -> TestResultFile:
    if kind not in KINDS:
        raise ValueError("bad_kind")
    rows, summary, title = ctx
    now = datetime.now(timezone.utc)
    if kind == "xlsx":
        data = await asyncio.to_thread(ex.to_xlsx, rows, summary, title)
    elif kind == "csv":
        data = ex.to_csv(rows)
    else:
        data = await asyncio.to_thread(ex.to_pdf, rows, summary, title, now)
    folder = Path(settings.exports_dir) / exam.public_code
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (ex.safe_filename(f"test_{exam.public_code}_{now:%Y%m%d_%H%M%S}") + f".{kind}")
    path.write_bytes(data)
    rec = TestResultFile(test_id=exam.id, kind=kind, path=str(path), size_bytes=len(data), created_by=admin_tg)
    session.add(rec)
    await session.flush()
    return rec
