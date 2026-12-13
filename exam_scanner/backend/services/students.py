from __future__ import annotations

import secrets
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.validators import generate_student_code, is_valid_student_code, normalize_full_name
from omr.layout import ID_MAX, ID_MIN
from backend.models import AdminAction, Student, User


class StudentNotFound(Exception):
    pass


class CodeAlreadyAssigned(Exception):
    pass


class CodeTaken(Exception):
    pass


class InvalidCode(Exception):
    pass


class CodeSpaceExhausted(Exception):
    """1000–9999 oralig'idagi 9000 ta ID hammasi band."""


async def get_user_by_telegram_id(session: AsyncSession, telegram_id: int) -> User | None:
    return await session.scalar(select(User).where(User.telegram_id == telegram_id))


async def get_student_by_user_id(session: AsyncSession, user_id: int) -> Student | None:
    return await session.scalar(select(Student).where(Student.user_id == user_id))


async def _try_set_code(session: AsyncSession, student: Student, code: str, assigned_by: int | None) -> bool:
    try:
        async with session.begin_nested():
            student.student_code = code
            student.code_assigned_by = assigned_by
            student.code_assigned_at = datetime.now(timezone.utc)
            await session.flush()
        return True
    except IntegrityError:           # parallel so'rov shu kodni olib ulgurgan
        student.student_code = None
        student.code_assigned_by = None
        student.code_assigned_at = None
        return False


async def auto_assign_code(session: AsyncSession, student: Student, assigned_by: int | None = None) -> Student:
    """Unikal 4 xonali ID (1000–9999) beradi. Mavjud ID HECH QACHON o'zgartirilmaydi.

    Avval tasodifiy urinishlar (UNIQUE cheklov poygadan himoya qiladi); band bo'lib ketsa bo'sh kodlar ro'yxatidan tanlanadi.
    """
    if student.student_code is not None:
        return student
    for _ in range(30):
        if await _try_set_code(session, student, generate_student_code(), assigned_by):
            return student
    used = set((await session.scalars(select(Student.student_code).where(Student.student_code.is_not(None)))).all())
    free = [str(c) for c in range(ID_MIN, ID_MAX + 1) if str(c) not in used]
    while free:
        pick = free.pop(secrets.randbelow(len(free)))
        if await _try_set_code(session, student, pick, assigned_by):
            return student
    raise CodeSpaceExhausted


async def ensure_admin_user(session: AsyncSession, *, telegram_id: int, full_name: str, language: str | None = None) -> User:
    """Admin uchun User yozuvi (O'QUVCHI yozuvi YARATILMAYDI: adminlar o'quvchi emas)."""
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is not None:
        return user
    try:
        async with session.begin_nested():
            user = User(telegram_id=telegram_id, full_name=full_name[:100] or "Admin", language=language)
            session.add(user)
            await session.flush()
        return user
    except IntegrityError:           # parallel kirish: boshqasi yaratib ulgurgan
        return await get_user_by_telegram_id(session, telegram_id)  # type: ignore[return-value]


async def create_students_bulk(session: AsyncSession, *, names: list[str], admin_telegram_id: int) -> list[Student]:
    """Bir nechta o'quvchini yaratadi; har biriga avtomatik unikal 4 xonali ID beriladi. Noto'g'ri nomlar e'tiborsiz (ValueError ro'yxati qaytmaydi)."""
    out: list[Student] = []
    for raw in names:
        try:
            name = normalize_full_name(raw)
        except ValueError:
            continue
        st = await create_student_without_telegram(session, full_name=name)
        await auto_assign_code(session, st, admin_telegram_id)
        out.append(st)
    return out


async def register_user(
    session: AsyncSession,
    *,
    telegram_id: int,
    full_name: str,
    phone: str | None,
    language: str | None,
) -> tuple[User, Student, bool]:
    """Foydalanuvchi + o'quvchi yozuvini yaratadi. Qayta chaqirilsa mavjudini qaytaradi.

    Qaytadi: (user, student, created).
    """
    existing = await get_user_by_telegram_id(session, telegram_id)
    if existing is None:
        try:
            async with session.begin_nested():
                user = User(telegram_id=telegram_id, full_name=full_name, phone=phone, language=language)
                session.add(user)
                await session.flush()
                student = Student(full_name=full_name, user_id=user.id)
                session.add(student)
                await session.flush()
                await auto_assign_code(session, student)      # ro'yxatdan o'tganda 4 xonali ID avtomatik
            return user, student, True
        except IntegrityError:
            # Parallel /start: boshqa so'rov ulgurdi, mavjudini olamiz
            existing = await get_user_by_telegram_id(session, telegram_id)
            if existing is None:
                raise
    student = await get_student_by_user_id(session, existing.id)
    if student is None:
        student = Student(full_name=existing.full_name, user_id=existing.id)
        session.add(student)
        await session.flush()
    await auto_assign_code(session, student)   # ID yo'q eski yozuvlar uchun ham (mavjud ID o'zgarmaydi)
    return existing, student, False


async def create_student_without_telegram(session: AsyncSession, *, full_name: str) -> Student:
    student = Student(full_name=full_name, user_id=None)
    session.add(student)
    await session.flush()
    return student   # ID: assign_student_code (admin kodi yoki avtomatik)


async def assign_student_code(
    session: AsyncSession,
    *,
    student_id: int,
    admin_telegram_id: int,
    code: str | None = None,
) -> Student:
    """O'quvchiga 4 xonali ID beradi (1000–9999). code=None bo'lsa unikal kod AVTOMATIK yaratiladi.

    Kod bir marta beriladi (o'zgartirish keyingi bosqichda audit bilan alohida jarayon).
    """
    student = await session.scalar(select(Student).where(Student.id == student_id).with_for_update())
    if student is None:
        raise StudentNotFound
    if student.student_code is not None:
        raise CodeAlreadyAssigned

    if code is None:
        try:
            return await auto_assign_code(session, student, admin_telegram_id)
        except CodeSpaceExhausted:
            raise CodeTaken from None
    if not is_valid_student_code(code):
        raise InvalidCode
    if await _try_set_code(session, student, code, admin_telegram_id):
        return student
    raise CodeTaken


async def audit(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    action: str,
    entity: str,
    entity_id: str | int | None = None,
    before: dict | None = None,
    after: dict | None = None,
) -> None:
    session.add(
        AdminAction(
            admin_telegram_id=admin_telegram_id,
            action=action,
            entity=entity,
            entity_id=None if entity_id is None else str(entity_id),
            before=before,
            after=after,
        )
    )
    await session.flush()


async def students_csv_bytes(session: AsyncSession) -> bytes:
    """O'quvchilar va 4 xonali ID lari (UTF-8 BOM bilan, Excel ochadi). Formula in'ektsiyasidan himoyalangan."""
    import csv, io  # noqa: E401, PLC0415
    rows = (await session.execute(select(Student.student_code, Student.full_name).order_by(Student.full_name))).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ID", "Ism-familiya"])
    for code, name in rows:
        w.writerow([code or "", ("'" + name) if name[:1] in "=+-@" else name])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")
