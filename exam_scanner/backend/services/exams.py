from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import Exam, ExamAnswerKey, TestResult
from backend.models.enums import ExamStatus
from omr.layout import ALL_FIELDS, FIELD_COUNT, QUESTION_COUNT, key_letters_for

_CODE = re.compile(r"[0-9]{4}")


class ExamError(Exception):
    def __init__(self, code: str, extra: dict | None = None):
        super().__init__(code)
        self.code, self.extra = code, extra or {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def create_exam(session: AsyncSession, *, code: str, name: str | None, created_by: int, question_count: int = QUESTION_COUNT) -> Exam:
    if question_count != QUESTION_COUNT:
        raise ExamError("bad_question_count")   # yagona format: 45 savol / 55 maydon
    if not _CODE.fullmatch(code):
        raise ExamError("invalid_code")
    exam = Exam(public_code=code, name=(name or None), created_by=created_by, question_count=question_count,
                status=ExamStatus.DRAFT.value)
    try:
        async with session.begin_nested():
            session.add(exam)
            await session.flush()
    except IntegrityError:
        raise ExamError("code_taken") from None  # arxivlangan testlar kodi ham band
    return exam


async def get_exam(session: AsyncSession, exam_id: uuid.UUID, *, for_update: bool = False) -> Exam:
    stmt = select(Exam).where(Exam.id == exam_id)
    if for_update:
        stmt = stmt.with_for_update()
    exam = await session.scalar(stmt)
    if exam is None:
        raise ExamError("exam_not_found")
    return exam


async def get_key(session: AsyncSession, exam_id: uuid.UUID) -> dict[int, str]:
    """maydon raqami (1..55) -> to'g'ri javob ('A'..'F' yoki 36–45 qismlari uchun 'T')."""
    rows = (await session.execute(select(ExamAnswerKey.q_no, ExamAnswerKey.correct).where(ExamAnswerKey.test_id == exam_id))).all()
    return {q: c for q, c in rows}


async def get_key_references(session: AsyncSession, exam_id: uuid.UUID) -> dict[int, str]:
    rows = (await session.execute(select(ExamAnswerKey.q_no, ExamAnswerKey.reference).where(
        ExamAnswerKey.test_id == exam_id, ExamAnswerKey.reference.is_not(None)))).all()
    return {q: r for q, r in rows}


async def save_key(session: AsyncSession, exam: Exam, answers: dict[int, str | None], *, replace: bool = False,
                   references: dict[int, str | None] | None = None) -> dict[int, str]:
    """Draft holatida javoblarni saqlaydi. None qiymat = o'sha maydon javobini o'chirish. replace=True: hammasini tozalab yozadi.

    Kalit 55 maydonli: 1–32 A–D, 33–35 A–F, 36(a)..45(b) maydonlarida 'T' (bo'yalishi kerak) yoki 'N' (bo'sh qolishi kerak)."""
    if exam.status != ExamStatus.DRAFT.value:
        raise ExamError("key_locked")
    for q, v in answers.items():
        if not 1 <= q <= FIELD_COUNT or (v is not None and v not in key_letters_for(q)):
            raise ExamError("invalid_answer", {"q": q})
    for q, ref in (references or {}).items():
        if not 1 <= q <= FIELD_COUNT or (ref is not None and len(ref) > 120):
            raise ExamError("invalid_reference", {"q": q})
    if replace:
        await session.execute(delete(ExamAnswerKey).where(ExamAnswerKey.test_id == exam.id))
    refs = references or {}
    for q, v in answers.items():
        if v is None:
            await session.execute(delete(ExamAnswerKey).where(ExamAnswerKey.test_id == exam.id, ExamAnswerKey.q_no == q))
        else:
            await session.merge(ExamAnswerKey(test_id=exam.id, q_no=q, correct=v, reference=refs.get(q)))
    for q, ref in refs.items():
        if q not in answers:
            row = await session.get(ExamAnswerKey, (exam.id, q))
            if row is None:
                raise ExamError("reference_without_key", {"q": q})
            row.reference = ref or None
    await session.flush()
    return await get_key(session, exam.id)


async def activate(session: AsyncSession, exam: Exam) -> Exam:
    if exam.status != ExamStatus.DRAFT.value:
        raise ExamError("not_draft")
    key = await get_key(session, exam.id)
    missing = [q for q in ALL_FIELDS if q not in key]
    if missing:  # 55 ta maydon belgilanmaguncha tasodifan faollashtirib bo'lmaydi
        raise ExamError("key_incomplete", {"missing": missing})
    exam.status = ExamStatus.ACTIVE.value
    exam.activated_at = _now()
    await session.flush()
    return exam


async def archive(session: AsyncSession, exam: Exam) -> Exam:
    if exam.status == ExamStatus.ARCHIVED.value:
        return exam
    exam.status = ExamStatus.ARCHIVED.value
    exam.archived_at = _now()
    await session.flush()
    return exam


async def exam_counts(session: AsyncSession, exam_id: uuid.UUID) -> dict:
    n = await session.scalar(select(func.count()).select_from(TestResult).where(TestResult.test_id == exam_id))
    return {"results": n or 0}
