"""Botda adminlarni boshqarish: faqat asosiy admin (.env dagi ADMIN_TELEGRAM_IDS)."""
from __future__ import annotations

import html
import logging

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, KeyboardButtonRequestUsers,
    Message, ReplyKeyboardMarkup, ReplyKeyboardRemove, TelegramObject,
)
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import get_settings
from backend.services import admins as admin_svc
from bot.handlers.admin import menu_markup

log = logging.getLogger("bot.owners")
router = Router(name="owners")

CANCEL = "❌ Bekor qilish"
ERRORS = {
    "bad_admin_id": "❗️ Telegram ID faqat raqamlardan iborat bo'ladi. Qaytadan yuboring.",
    "already_admin": "ℹ️ Bu odam allaqachon admin.",
    "admin_not_found": "Bu admin topilmadi.",
    "owner_protected": "Asosiy adminni o'chirib bo'lmaydi.",
}


def _is_owner(event: TelegramObject) -> bool:
    user = getattr(event, "from_user", None)
    return bool(user and admin_svc.is_owner(get_settings(), user.id))


router.message.filter(F.chat.type == "private", _is_owner)
router.callback_query.filter(F.data.startswith("adm:a"), _is_owner)


class AddAdmin(StatesGroup):
    waiting = State()


async def _list_view(session: AsyncSession) -> tuple[str, InlineKeyboardMarkup]:
    b = InlineKeyboardButton
    items = await admin_svc.list_admins(session)
    lines = "\n".join(f"• {html.escape(a.full_name)} — <code>{a.telegram_id}</code>" for a in items) or "Hali qo'shimcha admin yo'q."
    rows = [[b(text=f"🗑 {a.full_name}", callback_data=f"adm:adel:{a.telegram_id}")] for a in items[:50]]
    rows += [[b(text="➕ Admin qo'shish", callback_data="adm:aadd")], [b(text="◀️ Orqaga", callback_data="adm:menu")]]
    return f"👮 <b>Adminlar</b>\n{lines}", InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data == "adm:admins")
async def cb_admins(cb: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    text, kb = await _list_view(session)
    await cb.message.edit_text(text, reply_markup=kb)
    await cb.answer()


@router.callback_query(F.data == "adm:aadd")
async def cb_add(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AddAdmin.waiting)
    pick = KeyboardButton(text="👤 Kontaktlardan tanlash", request_users=KeyboardButtonRequestUsers(
        request_id=1, user_is_bot=False, max_quantity=1, request_name=True))
    await cb.message.answer(
        "➕ <b>Admin qo'shish</b>\nPastdagi tugma orqali odamni tanlang yoki uning <b>Telegram ID</b> raqamini yuboring.\n"
        "(U botga /start bossa, o'z ID raqamini ko'radi.)",
        reply_markup=ReplyKeyboardMarkup(keyboard=[[pick], [KeyboardButton(text=CANCEL)]], resize_keyboard=True))
    await cb.answer()


async def _finish_add(message: Message, state: FSMContext, session: AsyncSession, bot: Bot, telegram_id: str | int, name: str) -> None:
    if not name:
        try:
            chat = await bot.get_chat(int(str(telegram_id).strip()))
            name = " ".join(p for p in (chat.first_name, chat.last_name) if p) or (chat.title or "")
        except Exception:  # noqa: BLE001 - odam hali botga /start bosmagan bo'lishi mumkin
            name = ""
    try:
        row = await admin_svc.add_admin(session, get_settings(), owner_id=message.from_user.id,
                                        telegram_id=telegram_id, full_name=name)
    except admin_svc.AdminError as e:
        await message.answer(ERRORS.get(e.code, "Xatolik."))
        return
    await session.commit()
    await state.clear()
    try:
        await bot.send_message(row.telegram_id, "✅ Sizga admin huquqi berildi. /start bosing.")
        note = "Unga xabar yuborildi."
    except Exception:  # noqa: BLE001 - odam hali botga /start bosmagan bo'lishi mumkin
        note = "Unga botni ochib /start bosishini ayting."
    await message.answer(f"✅ <b>{html.escape(row.full_name)}</b> admin qilindi. {note}", reply_markup=ReplyKeyboardRemove())
    await message.answer("Menyu:", reply_markup=await menu_markup(message.from_user.id))


@router.message(AddAdmin.waiting, F.users_shared)
async def msg_shared(message: Message, state: FSMContext, session: AsyncSession, bot: Bot) -> None:
    user = message.users_shared.users[0]
    name = " ".join(p for p in (user.first_name, user.last_name) if p)
    await _finish_add(message, state, session, bot, user.user_id, name)


@router.message(AddAdmin.waiting, F.text == CANCEL)
async def msg_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Bekor qilindi.", reply_markup=ReplyKeyboardRemove())
    await message.answer("Menyu:", reply_markup=await menu_markup(message.from_user.id))


@router.message(AddAdmin.waiting, F.text, ~F.text.startswith("/"))
async def msg_id(message: Message, state: FSMContext, session: AsyncSession, bot: Bot) -> None:
    await _finish_add(message, state, session, bot, message.text, "")


@router.callback_query(F.data.startswith("adm:adel:"))
async def cb_del_ask(cb: CallbackQuery) -> None:
    tid = cb.data.rsplit(":", 1)[1]
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Ha, o'chirish", callback_data=f"adm:adelok:{tid}"),
                                                InlineKeyboardButton(text="Yo'q", callback_data="adm:admins")]])
    await cb.message.edit_text(f"<code>{html.escape(tid)}</code> adminlikdan olinsinmi?", reply_markup=kb)
    await cb.answer()


@router.callback_query(F.data.startswith("adm:adelok:"))
async def cb_del(cb: CallbackQuery, session: AsyncSession) -> None:
    try:
        await admin_svc.remove_admin(session, get_settings(), owner_id=cb.from_user.id,
                                     telegram_id=admin_svc.parse_telegram_id(cb.data.rsplit(":", 1)[1]))
        await session.commit()
        await cb.answer("O'chirildi")
    except admin_svc.AdminError as e:
        await cb.answer(ERRORS.get(e.code, "Xatolik."), show_alert=True)
    text, kb = await _list_view(session)
    await cb.message.edit_text(text, reply_markup=kb)
