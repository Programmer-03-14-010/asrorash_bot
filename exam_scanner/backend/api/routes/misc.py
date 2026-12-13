from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import current_user, get_session, require_admin
from backend.models import Exam, Student, StudentScan, User
from backend.services import settings_store
from backend.services.students import audit

router = APIRouter(prefix="/api", tags=["misc"])
_TPL_CACHE: dict = {}


@router.get("/template")
async def template_geometry(user: User = Depends(current_user)):
    """Titul geometriyasi (review oynasida doira kesimlarini ko'rsatish uchun)."""
    if not _TPL_CACHE:
        from omr.template import load_template  # noqa: PLC0415
        t = load_template()
        _TPL_CACHE.update({
            "std_w": t.std_w, "std_h": t.std_h, "radius": round(t.radius_px, 2),
            "answers": {str(q): [[round(x, 1), round(y, 1)] for x, y in row] for q, row in t.answers.items()},
            "field_count": t.field_count, "question_count": t.question_count,
        })
    return _TPL_CACHE


@router.get("/admin/dashboard")
async def dashboard(admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    day_ago = datetime.now(timezone.utc) - timedelta(days=1)
    by_status = dict((await session.execute(select(Exam.status, func.count()).group_by(Exam.status))).all())
    return {
        "tests": by_status,
        "students": await session.scalar(select(func.count()).select_from(Student)),
        "students_without_id": await session.scalar(select(func.count()).select_from(Student).where(Student.student_code.is_(None))),
        "scans_24h": await session.scalar(select(func.count()).select_from(StudentScan).where(StudentScan.created_at >= day_ago)),
        "pending_review": await session.scalar(select(func.count()).select_from(StudentScan).where(StudentScan.status == "NEEDS_REVIEW")),
        "failed_24h": await session.scalar(select(func.count()).select_from(StudentScan).where(
            StudentScan.created_at >= day_ago, StudentScan.status.in_(["FAILED", "INVALID_IMAGE"]))),
    }


class SettingIn(BaseModel):
    key: str
    value: bool | int


@router.get("/admin/settings")
async def get_settings_api(admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    return await settings_store.get_all(session)


@router.put("/admin/settings")
async def put_setting(body: SettingIn, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    before = await settings_store.get_all(session)
    try:
        await settings_store.set_value(session, body.key, body.value)
    except ValueError:
        raise HTTPException(422, {"code": "bad_setting"}) from None
    await audit(session, admin_telegram_id=admin.telegram_id, action="settings.update", entity="setting", entity_id=body.key,
                before={body.key: before.get(body.key)}, after={body.key: body.value})
    await session.commit()
    return await settings_store.get_all(session)
