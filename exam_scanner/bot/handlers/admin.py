"""Telegram admin paneli: /admin. Huquq faqat serverdagi ADMIN_TELEGRAM_IDS dan tekshiriladi."""
from __future__ import annotations

import html
import logging
import uuid
from pathlib import Path
from urllib.parse import quote

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup, Message, TelegramObject, WebAppInfo
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import get_settings
from backend.core.tunnel import get_miniapp_url
from backend.models import Exam, Student, StudentScan
from backend.services import rasch_svc
from backend.services.admins import is_admin, is_owner
from backend.services import export_runner, scans as scan_svc
from backend.services.students import CodeSpaceExhausted, audit, create_students_bulk, students_csv_bytes

log = logging.getLogger("bot.admin")
router = Router(name="admin")


async def _is_admin(event: TelegramObject, session: AsyncSession) -> bool:
    user = getattr(event, "from_user", None)
    return bool(user) and await is_admin(session, get_settings(), user.id)


router.message.filter(F.chat.type == "private", _is_admin)
router.callback_query.filter(F.data.startswith("adm:"), _is_admin)

STATUS_ICON = {"draft": "📝", "active": "🟢", "finished": "🏁", "archived": "📦"}


async def _app_button(text: str, page: str | None = None) -> InlineKeyboardButton | None:
    """Mini Appni (kerak bo'lsa aynan shu sahifada) ochuvchi tugma. Sahifa ?go= orqali uzatiladi (Telegram # qismini o'zi band qiladi)."""
    url = await get_miniapp_url(get_settings())
    if not url:
        return None
    if page:
        url += "?go=" + quote(page, safe="")
    return InlineKeyboardButton(text=text, web_app=WebAppInfo(url=url))


def _tname(e: Exam) -> str:
    return (e.name or "").strip() or "Nomsiz test"


class AddStudents(StatesGroup):
    waiting = State()


class FindStudent(StatesGroup):
    waiting = State()


def menu_text() -> str:
    return ("🛠 <b>Admin paneli</b>\n"
            "• O'quvchilarni shu yerda qo'shing — har biriga avtomatik 4 xonali ID beriladi.\n"
            "• Test yaratish, skanerlash va natijalar — «📷 Skanerlash / Ilova» orqali.")


async def menu_markup(user_id: int | None = None) -> InlineKeyboardMarkup:
    b = InlineKeyboardButton
    rows = []
    app = await _app_button("📷 Skanerlash / Ilova")
    if app:
        rows.append([app])
    new_test = await _app_button("➕ Yangi test", "/admin/test/new")
    if new_test:
        rows.append([new_test])
    rows += [
        [b(text="➕ O'quvchi qo'shish", callback_data="adm:addst"), b(text="🔎 O'quvchi qidirish", callback_data="adm:find")],
        [b(text="📄 ID ro'yxati (CSV)", callback_data="adm:idcsv"), b(text="👥 Statistika", callback_data="adm:stats")],
        [b(text="📚 Testlar va natijalar", callback_data="adm:tests"), b(text="🔎 Skanlarni tekshirish", callback_data="adm:review")],
    ]
    if is_owner(get_settings(), user_id):
        rows.append([b(text="👮 Adminlar", callback_data="adm:admins")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(menu_text(), reply_markup=await menu_markup(message.from_user.id))


@router.callback_query(F.data == "adm:menu")
async def cb_menu(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await cb.message.edit_text(menu_text(), reply_markup=await menu_markup(cb.from_user.id))
    await cb.answer()


@router.callback_query(F.data == "adm:stats")
async def cb_stats(cb: CallbackQuery, session: AsyncSession) -> None:
    by = dict((await session.execute(select(Exam.status, func.count()).group_by(Exam.status))).all())
    students = await session.scalar(select(func.count()).select_from(Student))
    pending = await session.scalar(select(func.count()).select_from(StudentScan).where(StudentScan.status == "NEEDS_REVIEW"))
    text = (f"📊 <b>Statistika</b>\nFaol testlar: <b>{by.get('active', 0)}</b> • Yakunlangan: <b>{by.get('finished', 0)}</b>\n"
            f"O'quvchilar: <b>{students}</b>\nTekshiruv kutayotgan skanlar: <b>{pending}</b>")
    await cb.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="◀️ Orqaga", callback_data="adm:menu")]]))
    await cb.answer()


@router.callback_query(F.data == "adm:tests")
async def cb_tests(cb: CallbackQuery, session: AsyncSession) -> None:
    exams = (await session.execute(select(Exam).order_by(Exam.created_at.desc()).limit(10))).scalars().all()
    rows = [[InlineKeyboardButton(text=f"{STATUS_ICON.get(e.status, '')} {_tname(e)} · #{e.public_code}", callback_data=f"adm:t:{e.id}")] for e in exams]
    rows.append([InlineKeyboardButton(text="◀️ Orqaga", callback_data="adm:menu")])
    await cb.message.edit_text("📚 <b>Oxirgi testlar</b>" if exams else "Hali test yaratilmagan. «➕ Yangi test» tugmasini bosing.",
                               reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    await cb.answer()


def _uuid(data: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(data.rsplit(":", 1)[1])
    except (ValueError, IndexError):
        return None


@router.callback_query(F.data.startswith("adm:t:"))
async def cb_test(cb: CallbackQuery, session: AsyncSession) -> None:
    exam_id = _uuid(cb.data)
    exam = await session.get(Exam, exam_id) if exam_id else None
    if exam is None:
        await cb.answer("Test topilmadi", show_alert=True)
        return
    await rasch_svc.ensure_fresh(session, exam)
    rows, _, summary = await scan_svc.build_result_rows(session, exam)
    pend = await scan_svc.scan_status_summary(session, exam.id)
    text = (f"{STATUS_ICON.get(exam.status, '')} <b>{html.escape(_tname(exam))}</b> (#{exam.public_code})\n"
            f"Holat: <b>{exam.status}</b>\nNatijalar: <b>{summary['participants']}</b>"
            f" • Eng yuqori: <b>{summary['max']}</b> • O'rtacha: <b>{summary['avg']}</b> • Eng past: <b>{summary['min']}</b>\n"
            f"Tekshiruv kutmoqda: <b>{pend['pending_review']}</b> • Jarayonda: <b>{pend['in_progress']}</b>")
    def _line(r):
        rasch = (f" • {r.score:.1f} ball • <b>{r.level}{'*' if r.approx else ''}</b>" if r.score is not None else "")
        return f"{r.rank}. {html.escape(r.full_name)} — {r.correct}/55 (1–35: {r.mcq_correct}, 36–45: {r.open_correct}/20){rasch}"
    top = "\n".join(_line(r) for r in rows[:10])
    if rows:
        text += (f"\n36–45 bo'yicha o'rtacha to'g'ri qism: <b>{sum(r.open_correct for r in rows) / len(rows):.1f}</b>/20")
    if top:
        text += f"\n\n🏆 <b>Top 10</b>\n{top}"
        if any(r.approx for r in rows[:10]):
            text += "\n\n<i>* taxminiy: qatnashchilar 30 tadan kam, ball to'g'ri javoblar ulushidan (0–75) olingan</i>"
    kb = [[InlineKeyboardButton(text="📗 Excel", callback_data=f"adm:xlsx:{exam.id}"),
           InlineKeyboardButton(text="📕 PDF", callback_data=f"adm:pdf:{exam.id}")]]
    if exam.status == "active":
        kb.append([InlineKeyboardButton(text="🏁 Testni yakunlash", callback_data=f"adm:fin:{exam.id}")])
    btn = await _app_button("📱 Ilovada ochish", f"/admin/test/{exam.id}")
    if btn:
        kb.append([btn])
    if exam.status == "active":
        scan_btn = await _app_button("📷 Skanerlash", f"/admin/scan?code={exam.public_code}")
        if scan_btn:
            kb.append([scan_btn])
    kb.append([InlineKeyboardButton(text="◀️ Orqaga", callback_data="adm:tests")])
    await cb.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))
    await cb.answer()


@router.callback_query(F.data.startswith("adm:fin:"))
async def cb_finish_ask(cb: CallbackQuery, session: AsyncSession) -> None:
    exam_id = _uuid(cb.data)
    exam = await session.get(Exam, exam_id) if exam_id else None
    if exam is None:
        await cb.answer("Test topilmadi", show_alert=True)
        return
    if exam.status != "active":
        await cb.answer("Bu test faol emas (allaqachon yakunlangan yoki qoralama).", show_alert=True)
        return
    s = await scan_svc.scan_status_summary(session, exam.id)
    info = (f"🏁 <b>{html.escape(_tname(exam))}</b> (#{exam.public_code}) yakunlansinmi?\n\n"
            f"Skanlar: <b>{s['scans_total']}</b> • Natijalar: <b>{s['results']}</b>\n"
            f"Tekshiruvda: <b>{s['pending_review']}</b> • Jarayonda: <b>{s['in_progress']}</b> • Xato: <b>{s['failed']}</b>")
    kb: list[list[InlineKeyboardButton]] = []
    if s["pending_total"] > 0:
        info += ("\n\n⚠️ Tekshirilmagan skanlar bor. Avval ularni tekshiring. Baribir yakunlash uchun ilovada sabab yozish talab qilinadi.")
        rv = await _app_button("🔎 Tekshirishni ochish", f"/admin/review?test={exam.id}")
        fin = await _app_button("🏁 Ilovada majburiy yakunlash", f"/admin/test/{exam.id}")
        kb += [[b] for b in (rv, fin) if b]
    else:
        info += "\n\nYakunlangach natijalar faqat audit bilan tuzatiladi. Reyting va ball/daraja qayd etiladi."
        kb.append([InlineKeyboardButton(text="✅ Ha, yakunlash", callback_data=f"adm:finok:{exam.id}")])
    kb.append([InlineKeyboardButton(text="◀️ Bekor qilish", callback_data=f"adm:t:{exam.id}")])
    await cb.message.edit_text(info, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))
    await cb.answer()


@router.callback_query(F.data.startswith("adm:finok:"))
async def cb_finish_do(cb: CallbackQuery, session: AsyncSession) -> None:
    exam_id = _uuid(cb.data)
    exam = await session.scalar(select(Exam).where(Exam.id == exam_id).with_for_update()) if exam_id else None
    if exam is None:
        await cb.answer("Test topilmadi", show_alert=True)
        return
    try:
        summary = await scan_svc.finish_exam(session, exam, force=False, note=None)
    except scan_svc.ScanError as e:
        await session.rollback()
        await cb.answer("Tekshirilmagan skanlar bor yoki test faol emas." if e.code in ("pending_scans", "not_active") else "Xatolik", show_alert=True)
        return
    if not summary.get("already_finished"):
        await audit(session, admin_telegram_id=cb.from_user.id, action="test.finish", entity="test", entity_id=exam.id,
                    after={"forced": False, "via": "bot", "summary": summary})
        try:
            async with session.begin_nested():
                await rasch_svc.run_rasch(session, exam, admin_tg=cb.from_user.id)
        except rasch_svc.RaschError:
            pass
    await session.commit()
    await cb_test(cb, session)   # yangilangan test kartasi (callback shu yerda javoblanadi)


@router.callback_query(F.data.regexp(r"^adm:(xlsx|pdf|csv):"))
async def cb_export(cb: CallbackQuery, session: AsyncSession) -> None:
    kind = cb.data.split(":")[1]
    exam_id = _uuid(cb.data)
    exam = await session.get(Exam, exam_id) if exam_id else None
    if exam is None:
        await cb.answer("Test topilmadi", show_alert=True)
        return
    await cb.answer("Fayl tayyorlanmoqda…")
    ctx = await export_runner.build_context(session, exam)
    rec = await export_runner.create_export(session, exam=exam, kind=kind, admin_tg=cb.from_user.id, settings=get_settings(), ctx=ctx)
    await session.commit()
    note = "" if exam.status == "finished" else "\n⚠️ Test hali yakunlanmagan: bu oraliq natijalar."
    await cb.message.answer_document(FSInputFile(rec.path, filename=Path(rec.path).name), caption=f"{_tname(exam)} (#{exam.public_code}){note}")


_BACK = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="◀️ Orqaga", callback_data="adm:menu")]])


@router.callback_query(F.data == "adm:addst")
async def cb_add_students(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AddStudents.waiting)
    await cb.message.edit_text(
        "➕ <b>O'quvchi qo'shish</b>\nIsm-familiyani yuboring. Bir nechta bo'lsa, <b>har bir qatorga bittadan</b> yozing:\n\n"
        "<code>Abdullaxo'ja Bahodirov\nMalika Karimova</code>\n\nHar biriga avtomatik 4 xonali ID beriladi.", reply_markup=_BACK)
    await cb.answer()


@router.message(AddStudents.waiting, F.text)
async def msg_add_students(message: Message, state: FSMContext, session: AsyncSession) -> None:
    names = [ln.strip() for ln in message.text.splitlines() if ln.strip()][:100]
    if not names:
        await message.answer("Ism-familiya yuboring.")
        return
    try:
        created = await create_students_bulk(session, names=names, admin_telegram_id=message.from_user.id)
    except CodeSpaceExhausted:
        await session.rollback()
        await message.answer("❗️ 4 xonali ID lar tugadi (maks. 9000 o'quvchi).")
        return
    await session.commit()
    if not created:
        await message.answer("❗️ Ism-familiya noto'g'ri (kamida ism va familiya, 3+ harf). Qaytadan yuboring.")
        return
    lines = "\n".join(f"<code>{s.student_code}</code> — {html.escape(s.full_name)}" for s in created)
    skipped = len(names) - len(created)
    extra = f"\n\n⚠️ {skipped} ta qator noto'g'ri bo'lgani uchun o'tkazib yuborildi." if skipped else ""
    await state.clear()
    await message.answer(f"✅ <b>{len(created)} ta o'quvchi qo'shildi:</b>\n{lines}{extra}\n\nBu ID larni o'quvchilarga bering: titulda «ID raqam» bo'limini shu raqam bilan bo'yaydilar.",
                         reply_markup=await menu_markup(message.from_user.id))


@router.callback_query(F.data == "adm:find")
async def cb_find(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(FindStudent.waiting)
    await cb.message.edit_text("🔎 Ism yoki 4 xonali ID yuboring:", reply_markup=_BACK)
    await cb.answer()


@router.message(FindStudent.waiting, F.text)
async def msg_find(message: Message, state: FSMContext, session: AsyncSession) -> None:
    q = message.text.strip()
    cond = Student.full_name.icontains(q, autoescape=True)
    if q.isdigit():
        cond = cond | (Student.student_code == q)
    rows = (await session.execute(select(Student).where(cond).order_by(Student.full_name).limit(20))).scalars().all()
    await state.clear()
    text = "\n".join(f"<code>{s.student_code}</code> — {html.escape(s.full_name)}" for s in rows) or "Hech narsa topilmadi."
    await message.answer(f"🔎 <b>Natija</b> ({len(rows)}):\n{text}", reply_markup=await menu_markup(message.from_user.id))


@router.callback_query(F.data == "adm:idcsv")
async def cb_idcsv(cb: CallbackQuery, session: AsyncSession) -> None:
    from aiogram.types import BufferedInputFile  # noqa: PLC0415
    data = await students_csv_bytes(session)
    await cb.message.answer_document(BufferedInputFile(data, filename="oquvchilar_id.csv"), caption="O'quvchilar va ID lari")
    await cb.answer()


@router.callback_query(F.data == "adm:review")
async def cb_review(cb: CallbackQuery, session: AsyncSession) -> None:
    n = await session.scalar(select(func.count()).select_from(StudentScan).where(StudentScan.status == "NEEDS_REVIEW"))
    kb = []
    btn = await _app_button("🔎 Tekshirishni ochish", "/admin/review")
    if btn:
        kb.append([btn])
    kb.append([InlineKeyboardButton(text="◀️ Orqaga", callback_data="adm:menu")])
    await cb.message.edit_text(f"🔎 Tekshiruv kutayotgan skanlar: <b>{n}</b>", reply_markup=InlineKeyboardMarkup(inline_keyboard=kb))
    await cb.answer()
