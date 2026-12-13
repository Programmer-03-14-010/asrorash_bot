from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import AppSetting

DEFAULTS: dict[str, Any] = {
    "student_max_attempts": 5,          # o'quvchi bitta testga necha marta skan qila oladi
    "allow_student_resubmit": False,    # yakuniy natija bo'lgach o'quvchi qayta topshira oladimi
    "review_multiple_marks": True,      # ko'p belgi admin reviewga tushsinmi
}


async def get_all(session: AsyncSession) -> dict[str, Any]:
    rows = (await session.execute(select(AppSetting))).scalars().all()
    out = dict(DEFAULTS)
    out.update({r.key: r.value for r in rows if r.key in DEFAULTS})
    return out


async def set_value(session: AsyncSession, key: str, value: Any) -> None:
    if key not in DEFAULTS or type(value) is not type(DEFAULTS[key]):
        raise ValueError("bad_setting")
    if key == "student_max_attempts" and not 1 <= value <= 50:
        raise ValueError("bad_setting")
    row = await session.get(AppSetting, key)
    if row is None:
        session.add(AppSetting(key=key, value=value))
    else:
        row.value = value
    await session.flush()
