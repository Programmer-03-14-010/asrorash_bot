"""Adminlarni boshqarish (faqat asosiy admin)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import get_session, require_admin
from backend.core.config import Settings, get_settings
from backend.models import User
from backend.services import admins as admin_svc

router = APIRouter(prefix="/api/admin/admins", tags=["admins"])
log = logging.getLogger("api.admins")

_STATUS = {"bad_admin_id": 422, "already_admin": 409, "owner_protected": 409, "admin_not_found": 404, "owner_only": 403}


def _http(e: admin_svc.AdminError) -> HTTPException:
    return HTTPException(_STATUS.get(e.code, 409), {"code": e.code})


async def require_owner(admin: User = Depends(require_admin), settings: Settings = Depends(get_settings)) -> User:
    if not admin_svc.is_owner(settings, admin.telegram_id):
        raise HTTPException(403, {"code": "owner_only"})
    return admin


class AdminIn(BaseModel):
    telegram_id: str = Field(min_length=1, max_length=20)
    full_name: str = Field(default="", max_length=120)


async def _notify(settings: Settings, telegram_id: int) -> bool:
    """Yangi adminga xabar. U hali botga /start bosmagan bo'lsa Telegram ruxsat bermaydi — bu xato emas."""
    import httpx  # noqa: PLC0415
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(f"https://api.telegram.org/bot{settings.bot_token}/sendMessage",
                                  data={"chat_id": str(telegram_id), "text": "✅ Sizga admin huquqi berildi. /start bosing."})
        return r.status_code == 200
    except httpx.HTTPError:
        log.warning("admin_notify_failed")
        return False


async def fetch_tg_name(settings: Settings, telegram_id: int) -> str:
    """Telegramdagi ismni oladi (odam botga /start bosgan bo'lsa). Topilmasa bo'sh qaytadi."""
    import httpx  # noqa: PLC0415
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(f"https://api.telegram.org/bot{settings.bot_token}/getChat", params={"chat_id": str(telegram_id)})
        if r.status_code == 200:
            c = r.json().get("result", {})
            return " ".join(p for p in (c.get("first_name"), c.get("last_name")) if p) or c.get("title") or ""
    except httpx.HTTPError:
        log.warning("admin_getchat_failed")
    return ""


@router.get("")
async def list_all(owner: User = Depends(require_owner), session: AsyncSession = Depends(get_session),
                   settings: Settings = Depends(get_settings)):
    return {"owners": sorted(settings.admin_ids),
            "items": [{"telegram_id": a.telegram_id, "full_name": a.full_name, "created_at": a.created_at}
                      for a in await admin_svc.list_admins(session)]}


@router.post("", status_code=201)
async def add(body: AdminIn, owner: User = Depends(require_owner), session: AsyncSession = Depends(get_session),
              settings: Settings = Depends(get_settings)):
    name = body.full_name.strip()
    if not name:
        try:
            name = await fetch_tg_name(settings, admin_svc.parse_telegram_id(body.telegram_id))
        except admin_svc.AdminError:
            name = ""
    try:
        row = await admin_svc.add_admin(session, settings, owner_id=owner.telegram_id,
                                        telegram_id=body.telegram_id, full_name=name)
    except admin_svc.AdminError as e:
        await session.rollback()
        raise _http(e) from None
    await session.commit()
    return {"telegram_id": row.telegram_id, "full_name": row.full_name, "notified": await _notify(settings, row.telegram_id)}


@router.delete("/{telegram_id}")
async def remove(telegram_id: int, owner: User = Depends(require_owner), session: AsyncSession = Depends(get_session),
                 settings: Settings = Depends(get_settings)):
    try:
        await admin_svc.remove_admin(session, settings, owner_id=owner.telegram_id, telegram_id=telegram_id)
    except admin_svc.AdminError as e:
        await session.rollback()
        raise _http(e) from None
    await session.commit()
    return {"removed": True}
