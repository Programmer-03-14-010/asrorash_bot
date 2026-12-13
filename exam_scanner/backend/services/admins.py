"""Adminlar: asosiy (.env dagi ADMIN_TELEGRAM_IDS) + ular qo'shgan qo'shimcha adminlar (bot_admins jadvali).

Faqat asosiy admin admin qo'shadi/o'chiradi. Huquq har so'rovda bazadan tekshiriladi: o'chirilgan admin darhol kira olmaydi.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings
from backend.models import BotAdmin
from backend.services.students import audit

MAX_TELEGRAM_ID = 2**52


class AdminError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def is_owner(settings: Settings, telegram_id: int | None) -> bool:
    return telegram_id is not None and telegram_id in settings.admin_ids


async def is_admin(session: AsyncSession, settings: Settings, telegram_id: int | None) -> bool:
    if telegram_id is None:
        return False
    if is_owner(settings, telegram_id):
        return True
    return await session.scalar(select(BotAdmin.telegram_id).where(BotAdmin.telegram_id == telegram_id)) is not None


def parse_telegram_id(raw: str | int) -> int:
    text = str(raw).strip()
    if not (text.isascii() and text.isdigit()) or not 0 < int(text) < MAX_TELEGRAM_ID:
        raise AdminError("bad_admin_id")
    return int(text)


async def list_admins(session: AsyncSession) -> list[BotAdmin]:
    return list((await session.scalars(select(BotAdmin).order_by(BotAdmin.created_at, BotAdmin.telegram_id))).all())


async def add_admin(session: AsyncSession, settings: Settings, *, owner_id: int, telegram_id: str | int, full_name: str = "") -> BotAdmin:
    if not is_owner(settings, owner_id):
        raise AdminError("owner_only")
    tid = parse_telegram_id(telegram_id)
    if await is_admin(session, settings, tid):
        raise AdminError("already_admin")
    row = BotAdmin(telegram_id=tid, full_name=(full_name or "").strip()[:120] or f"Admin {tid}", added_by=owner_id)
    try:
        async with session.begin_nested():
            session.add(row)
            await session.flush()
    except IntegrityError:
        raise AdminError("already_admin") from None
    await audit(session, admin_telegram_id=owner_id, action="admin.add", entity="admin", entity_id=tid,
                after={"full_name": row.full_name})
    return row


def is_placeholder_name(name: str | None) -> bool:
    n = (name or "").strip()
    return not n or n.startswith("Admin ") and n[6:].isdigit()


async def sync_admin_name(session: AsyncSession, telegram_id: int, name: str | None) -> None:
    """Admin ismi hali haqiqiy emas (ID bilan qo'shilgan) bo'lsa, Telegramdagi ismga almashtiradi."""
    name = (name or "").strip()[:120]
    if not name:
        return
    row = await session.get(BotAdmin, telegram_id)
    if row is not None and is_placeholder_name(row.full_name):
        row.full_name = name
        await session.flush()


async def remove_admin(session: AsyncSession, settings: Settings, *, owner_id: int, telegram_id: int) -> None:
    if not is_owner(settings, owner_id):
        raise AdminError("owner_only")
    if is_owner(settings, telegram_id):
        raise AdminError("owner_protected")
    row = await session.get(BotAdmin, telegram_id)
    if row is None:
        raise AdminError("admin_not_found")
    await audit(session, admin_telegram_id=owner_id, action="admin.remove", entity="admin", entity_id=telegram_id,
                before={"full_name": row.full_name})
    await session.delete(row)
    await session.flush()
