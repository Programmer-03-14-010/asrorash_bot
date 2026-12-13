"""Bot FAQAT adminlar uchun. Oddiy foydalanuvchi hech narsa qila olmaydi (yozuv ham yaratilmaydi)."""
from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import get_settings
from backend.services.admins import is_admin, sync_admin_name

log = logging.getLogger("bot.start")
router = Router(name="start")


def denied_text(user_id: int | None) -> str:
    return ("🔒 Bu bot faqat administratorlar uchun."
            + (f"\nSizning Telegram ID: <code>{user_id}</code> (admin bo'lish uchun asosiy adminga yuboring)." if user_id else ""))


@router.message(F.chat.type == "private", CommandStart())
async def cmd_start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    from bot.handlers.admin import menu_text, menu_markup  # noqa: PLC0415  (aylanma importdan qochish)
    uid = message.from_user.id if message.from_user else None
    if not await is_admin(session, get_settings(), uid):
        await message.answer(denied_text(uid))
        return
    await sync_admin_name(session, uid, message.from_user.full_name)
    await session.commit()
    await state.clear()
    await message.answer(menu_text(), reply_markup=await menu_markup(uid))


@router.message(F.chat.type == "private")
async def deny_everyone_else(message: Message, session: AsyncSession) -> None:
    """Admin bo'lmaganlarning har qanday xabariga bitta qisqa rad javobi (admin buyruqlari admin routerida ushlanadi)."""
    uid = message.from_user.id if message.from_user else None
    if not await is_admin(session, get_settings(), uid):
        await message.answer(denied_text(uid))
