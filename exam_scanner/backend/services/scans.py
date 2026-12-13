"""Skan hayot sikli: yuklash qoidalari -> OMR -> natija -> review -> yakunlash -> tuzatish."""
from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import (
    Exam, ScanAnswer, ScanReviewQueue, Student, StudentScan, TestResult,
)
from backend.models.enums import ExamStatus, ScanStatus
from backend.services import settings_store
from backend.services import rasch_svc
from backend.services.exams import get_key
from backend.services.exports import ResultRow
from rasch import display_score
from backend.services.grading import ANSWERED, BLANK, MULTIPLE, UNCERTAIN, assign_ranks, field_is_correct, grade, stats
from omr.layout import FIELD_COUNT, is_mcq, letters_for

log = logging.getLogger("scans")


class ScanError(Exception):
    def __init__(self, code: str, extra: dict | None = None):
        super().__init__(code)
        self.code, self.extra = code, extra or {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- yuklash qoidalari
async def check_student_policy(session: AsyncSession, *, exam: Exam, student: Student | None) -> None:
    """O'quvchi uchun limit: bitta testda bitta yakuniy topshirish, urinishlar chegarasi, parallel skan yo'q."""
    if student is None or not student.student_code:
        raise ScanError("no_student_id")  # admin ID bermaguncha skan qilib bo'lmaydi
    cfg = await settings_store.get_all(session)
    has_result = await session.scalar(
        select(func.count()).select_from(TestResult).where(TestResult.test_id == exam.id, TestResult.student_id == student.id)
    )
    if has_result and not cfg["allow_student_resubmit"]:
        raise ScanError("already_submitted")
    in_flight = await session.scalar(
        select(func.count()).select_from(StudentScan).where(
            StudentScan.test_id == exam.id, StudentScan.student_id == student.id,
            StudentScan.status.in_([ScanStatus.QUEUED.value, ScanStatus.PROCESSING.value]),
        )
    )
    if in_flight:
        raise ScanError("scan_in_progress")
    attempts = await session.scalar(
        select(func.count()).select_from(StudentScan).where(StudentScan.test_id == exam.id, StudentScan.student_id == student.id)
    )
    if (attempts or 0) >= cfg["student_max_attempts"]:
        raise ScanError("attempt_limit")


async def create_scan(
    session: AsyncSession, *, exam: Exam, scanned_by: int, source: str, student_id: int | None,
    idempotency_key: str, image_path: str,
) -> tuple[StudentScan, bool]:
    """Idempotent: bir xil (test, kalit) takror yuborilsa mavjud skan qaytadi, ikkinchi marta hisoblanmaydi."""
    existing = await session.scalar(
        select(StudentScan).where(StudentScan.test_id == exam.id, StudentScan.idempotency_key == idempotency_key)
    )
    if existing:
        return existing, False
    attempt_no = 1
    if student_id is not None:  # (test, student, attempt_no) UNIQUE: har bir urinish alohida raqam oladi
        last = await session.scalar(select(func.max(StudentScan.attempt_no)).where(
            StudentScan.test_id == exam.id, StudentScan.student_id == student_id))
        attempt_no = (last or 0) + 1
    scan = StudentScan(test_id=exam.id, scanned_by=scanned_by, source=source, student_id=student_id, attempt_no=attempt_no,
                       idempotency_key=idempotency_key, image_path=image_path, status=ScanStatus.QUEUED.value)
    try:
        async with session.begin_nested():
            session.add(scan)
            await session.flush()
    except IntegrityError:
        existing = await session.scalar(
            select(StudentScan).where(StudentScan.test_id == exam.id, StudentScan.idempotency_key == idempotency_key)
        )
        if existing:
            return existing, False
        raise
    return scan, True


# --------------------------------------------------------------------------- OMR ishga tushirish
def _run_omr(image_path: str, sheet_path: str, review_multiple: bool):
    import cv2  # noqa: PLC0415  (API jarayonida OpenCV yuklanmasin)
    from omr.config import OmrConfig  # noqa: PLC0415
    from omr.pipeline import scan_image  # noqa: PLC0415

    img = cv2.imread(image_path, cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError("image_unreadable")
    outcome = scan_image(img, cfg=OmrConfig(review_multiple_marks=review_multiple), run_ocr=True)
    saved = None
    if outcome.warped_gray is not None:
        cv2.imwrite(sheet_path, outcome.warped_gray, [cv2.IMWRITE_JPEG_QUALITY, 85])
        saved = sheet_path
    outcome.warped_gray = None  # xotirani bo'shatish
    return outcome, saved


def sheet_path_for(image_path: str) -> str:
    return str(Path(image_path).with_name(Path(image_path).stem + "_sheet.jpg"))


async def process_scan(session: AsyncSession, scan_id: uuid.UUID) -> None:
    scan = await session.scalar(select(StudentScan).where(StudentScan.id == scan_id).with_for_update())
    if scan is None or scan.status not in (ScanStatus.QUEUED.value, ScanStatus.PROCESSING.value):
        return  # job takror ishga tushsa ham ikki marta hisoblanmaydi
    scan.status = ScanStatus.PROCESSING.value
    image_path = scan.image_path
    await session.commit()

    cfg = await settings_store.get_all(session)
    try:
        outcome, sheet = await asyncio.to_thread(
            _run_omr, image_path, sheet_path_for(image_path), bool(cfg["review_multiple_marks"])
        )
    except Exception as exc:  # noqa: BLE001
        log.exception("omr_failed", extra={"scan_id": str(scan_id)})
        scan = await session.get(StudentScan, scan_id)
        scan.status = ScanStatus.FAILED.value
        scan.error_message = f"{type(exc).__name__}: {exc}"[:500]
        scan.processed_at = _now()
        await session.commit()
        return

    scan = await session.scalar(select(StudentScan).where(StudentScan.id == scan_id).with_for_update())
    exam = await session.get(Exam, scan.test_id)
    await apply_outcome(session, scan, exam, outcome, sheet)
    await session.commit()


async def _next_attempt_no(session: AsyncSession, scan: StudentScan, student_id: int | None) -> int:
    """Shu o'quvchining shu testdagi keyingi urinish raqami (autoflush o'chirilgan: yarim holat bazaga tushmasin)."""
    if student_id is None:
        return scan.attempt_no
    with session.no_autoflush:
        last = await session.scalar(
            select(func.max(StudentScan.attempt_no)).where(
                StudentScan.test_id == scan.test_id, StudentScan.student_id == student_id, StudentScan.id != scan.id
            )
        )
    return (last or 0) + 1


async def apply_outcome(session: AsyncSession, scan: StudentScan, exam: Exam, outcome, sheet_path: str | None) -> None:
    from omr.ocr import name_match_score  # noqa: PLC0415
    from omr.config import OmrConfig  # noqa: PLC0415

    scan.template_version = outcome.template_version
    scan.processed_at = _now()
    scan.quality_metrics = {**outcome.quality, "flags": outcome.flags, "reasons": outcome.reasons,
                            "counts": outcome.counts, "sheet": sheet_path}
    if outcome.status == "INVALID_IMAGE":
        scan.status = ScanStatus.INVALID_IMAGE.value
        scan.error_message = ",".join(outcome.reasons)
        return

    scan.id_read = outcome.student_id.text
    scan.id_confidence = outcome.student_id.confidence
    scan.ocr_name = outcome.name_text
    await session.execute(delete(ScanAnswer).where(ScanAnswer.scan_id == scan.id))
    for a in outcome.answers:
        session.add(ScanAnswer(scan_id=scan.id, q_no=a.q_no, status=a.status, value=a.value,
                               confidence=a.confidence, fill_ratios=a.fills))

    reasons = list(outcome.reasons)
    student: Student | None = None
    if outcome.student_id.complete:
        student = await session.scalar(select(Student).where(Student.student_code == outcome.student_id.text))
        if student is None:
            reasons.append("unknown_student_id")

    if scan.source == "student":
        own = await session.get(Student, scan.student_id) if scan.student_id else None
        if student is not None and own is not None and student.id != own.id:
            reasons.append("id_mismatch_with_account")  # o'quvchi boshqaning titulini skan qilgan bo'lishi mumkin
        student = own
    else:
        # O'quvchi titul ID siga qarab aniqlanadi. Urinish raqami student_id bilan BIRGA o'rnatiladi (unikal cheklov uchun).
        scan.attempt_no = await _next_attempt_no(session, scan, student.id if student else None)
        scan.student_id = student.id if student else None
        if student is not None:   # bir o'quvchining ikkinchi titulini jimgina ustiga yozmaymiz: admin qaror qiladi
            with session.no_autoflush:
                prev = await session.scalar(select(TestResult.id).where(TestResult.test_id == exam.id,
                                                                         TestResult.student_id == student.id))
            if prev is not None:
                reasons.append("duplicate_submission")

    if exam.status != ExamStatus.ACTIVE.value:
        reasons.append("exam_not_active")
    if outcome.name_text and student is not None:
        score = name_match_score(outcome.name_text, student.full_name)
        scan.ocr_match_score = round(score, 3)
        if score < OmrConfig().name_match_min:
            reasons.append("name_mismatch")  # darhol rad etilmaydi: admin ko'rib chiqadi

    if reasons:
        scan.status = ScanStatus.NEEDS_REVIEW.value
        session.add(ScanReviewQueue(scan_id=scan.id, reason=reasons[0][:64], details={"reasons": reasons}))
        await session.flush()
        return

    scan.status = ScanStatus.AUTO_OK.value
    await session.flush()
    await upsert_result(session, scan=scan, exam=exam)


# --------------------------------------------------------------------------- natija
async def _scan_answers(session: AsyncSession, scan_id: uuid.UUID) -> dict[int, tuple[str, str | None]]:
    rows = (await session.execute(select(ScanAnswer).where(ScanAnswer.scan_id == scan_id))).scalars().all()
    return {r.q_no: (r.status, r.value) for r in rows}


async def upsert_result(session: AsyncSession, *, scan: StudentScan, exam: Exam) -> TestResult:
    key = await get_key(session, exam.id)
    g = grade(await _scan_answers(session, scan.id), key, FIELD_COUNT)
    row = await session.scalar(
        select(TestResult).where(TestResult.test_id == exam.id, TestResult.student_id == scan.student_id).with_for_update()
    )
    if row is None:
        row = TestResult(test_id=exam.id, student_id=scan.student_id, scan_id=scan.id, total_questions=g.total,
                         correct=g.correct, wrong=g.wrong, blank=g.blank, multiple=g.multiple,
                         uncertain=g.uncertain, percent=g.percent, status="provisional")
        session.add(row)
    else:
        row.scan_id, row.total_questions = scan.id, g.total
        row.correct, row.wrong, row.blank, row.multiple, row.uncertain, row.percent = (
            g.correct, g.wrong, g.blank, g.multiple, g.uncertain, g.percent)
    await session.flush()
    await rasch_svc.mark_stale(session, exam.id)
    return row


async def build_result_rows(session: AsyncSession, exam: Exam) -> tuple[list[ResultRow], list[TestResult], dict]:
    q = (select(TestResult, Student, StudentScan.created_at)
         .join(Student, Student.id == TestResult.student_id)
         .join(StudentScan, StudentScan.id == TestResult.scan_id)
         .where(TestResult.test_id == exam.id))
    data = (await session.execute(q)).all()
    ranks = assign_ranks([(r.id, r.correct) for r, _, _ in data])
    data.sort(key=lambda t: (ranks[t[0].id], t[1].full_name.lower()))
    # bo'limlar bo'yicha (1–35 / 36–45) to'g'ri javoblar
    key = await get_key(session, exam.id)
    sections: dict[uuid.UUID, list[int]] = {}
    fieldmap: dict[uuid.UUID, dict[int, str]] = {}
    scan_ids = [r.scan_id for r, _, _ in data]
    if scan_ids:
        arows = (await session.execute(select(ScanAnswer.scan_id, ScanAnswer.q_no, ScanAnswer.status, ScanAnswer.value)
                                       .where(ScanAnswer.scan_id.in_(scan_ids)))).all()
        for sid, qn, st, val in arows:
            sec = sections.setdefault(sid, [0, 0])
            ok = bool(field_is_correct(qn, st, val, key[qn])) if qn in key else False
            if ok:
                sec[0 if is_mcq(qn) else 1] += 1
            fieldmap.setdefault(sid, {})[qn] = "?" if st == UNCERTAIN else ("1" if ok else "0")
    persons = len(data)
    disp = {r.id: display_score(r.rasch_score, r.correct, r.total_questions, persons) for r, _, _ in data}
    rows = [ResultRow(ranks[r.id], s.student_code or "", s.full_name, r.correct, r.wrong, r.blank, r.uncertain,
                      r.multiple, float(r.percent), exam.public_code, created,
                      mcq_correct=sections.get(r.scan_id, [0, 0])[0], open_correct=sections.get(r.scan_id, [0, 0])[1],
                      rasch_theta=r.rasch_theta, rasch_score=r.rasch_score, score=disp[r.id][0], approx=disp[r.id][1],
                      fields=tuple(fieldmap.get(r.scan_id, {}).get(f, "") for f in range(1, FIELD_COUNT + 1)))
            for r, s, created in data]
    total = data[0][0].total_questions if data else FIELD_COUNT
    summary = stats([r.correct for r, _, _ in data], total)
    return rows, [r for r, _, _ in data], summary


# --------------------------------------------------------------------------- admin review
def _apply_overrides(rows: dict[int, ScanAnswer], overrides: dict[int, str], admin_tg: int) -> None:
    for qn, v in overrides.items():
        row = rows.get(qn)
        allowed = (*letters_for(qn), "BLANK") + (("MULTIPLE_MARK",) if is_mcq(qn) else ())
        if row is None or v not in allowed:
            raise ScanError("invalid_override", {"q": qn})
        if row.original_status is None:
            row.original_status = row.status
        if v in letters_for(qn):
            row.status, row.value = ANSWERED, v
        elif v == "BLANK":
            row.status, row.value = BLANK, None
        else:
            row.status, row.value = MULTIPLE, None
        row.reviewed_by = admin_tg


async def resolve_scan(
    session: AsyncSession, *, scan: StudentScan, exam: Exam, admin_tg: int,
    student_code: str | None, overrides: dict[int, str],
) -> TestResult:
    if scan.status != ScanStatus.NEEDS_REVIEW.value:
        raise ScanError("not_in_review")
    if exam.status != ExamStatus.ACTIVE.value:
        raise ScanError("exam_not_active")  # yakunlangan testda faqat 'correction' jarayoni
    target_id = scan.student_id
    if student_code:
        st = await session.scalar(select(Student).where(Student.student_code == student_code))
        if st is None:
            raise ScanError("unknown_student_id")
        target_id = st.id
    if target_id is None:
        raise ScanError("student_required")

    rows = {r.q_no: r for r in (await session.execute(select(ScanAnswer).where(ScanAnswer.scan_id == scan.id))).scalars()}
    _apply_overrides(rows, overrides, admin_tg)
    remaining = sorted(q for q, r in rows.items() if r.status == UNCERTAIN)
    if remaining:
        raise ScanError("uncertain_remaining", {"qs": remaining})

    scan.attempt_no = await _next_attempt_no(session, scan, target_id)   # student_id bilan BIRGA (unikal cheklov)
    scan.student_id = target_id
    scan.status = ScanStatus.CONFIRMED.value
    for qr in (await session.execute(select(ScanReviewQueue).where(ScanReviewQueue.scan_id == scan.id, ScanReviewQueue.resolved_at.is_(None)))).scalars():
        qr.resolved_by, qr.resolution, qr.resolved_at = admin_tg, "confirmed", _now()
    await session.flush()
    return await upsert_result(session, scan=scan, exam=exam)


async def reject_scan(session: AsyncSession, *, scan: StudentScan, admin_tg: int) -> None:
    if scan.status != ScanStatus.NEEDS_REVIEW.value:
        raise ScanError("not_in_review")
    scan.status = ScanStatus.REJECTED.value
    for qr in (await session.execute(select(ScanReviewQueue).where(ScanReviewQueue.scan_id == scan.id, ScanReviewQueue.resolved_at.is_(None)))).scalars():
        qr.resolved_by, qr.resolution, qr.resolved_at = admin_tg, "rejected", _now()
    await session.flush()


# --------------------------------------------------------------------------- yakunlash va tuzatish
async def scan_status_summary(session: AsyncSession, exam_id: uuid.UUID) -> dict:
    rows = (await session.execute(
        select(StudentScan.status, func.count()).where(StudentScan.test_id == exam_id).group_by(StudentScan.status)
    )).all()
    by = {s: n for s, n in rows}
    results = await session.scalar(select(func.count()).select_from(TestResult).where(TestResult.test_id == exam_id))
    pending = by.get("NEEDS_REVIEW", 0) + by.get("QUEUED", 0) + by.get("PROCESSING", 0)
    return {"scans_total": sum(by.values()), "by_status": by, "results": results or 0,
            "pending_review": by.get("NEEDS_REVIEW", 0), "in_progress": by.get("QUEUED", 0) + by.get("PROCESSING", 0),
            "pending_total": pending, "failed": by.get("FAILED", 0) + by.get("INVALID_IMAGE", 0)}


async def finish_exam(session: AsyncSession, exam: Exam, *, force: bool, note: str | None) -> dict:
    if exam.status == ExamStatus.FINISHED.value:
        return {"already_finished": True, **await scan_status_summary(session, exam.id)}
    if exam.status != ExamStatus.ACTIVE.value:
        raise ScanError("not_active")
    summary = await scan_status_summary(session, exam.id)
    if summary["pending_total"] > 0:
        if not force:
            raise ScanError("pending_scans", summary)
        if not note or len(note.strip()) < 5:
            raise ScanError("force_note_required", summary)  # tekshirilmagan holda yakunlash uchun aniq qayd shart
    results = (await session.execute(select(TestResult).where(TestResult.test_id == exam.id).with_for_update())).scalars().all()
    ranks = assign_ranks([(r.id, r.correct) for r in results])
    for r in results:
        r.rank, r.status, r.finalized_at = ranks[r.id], "final", _now()
    exam.status, exam.finished_at = ExamStatus.FINISHED.value, _now()
    await session.flush()
    return {"already_finished": False, "forced": bool(summary["pending_total"]), **summary}


async def correct_result(
    session: AsyncSession, *, result_id: int, admin_tg: int, overrides: dict[int, str],
) -> tuple[dict, dict]:
    """Admin tuzatishi (audit bilan). Yakunlangan testda natijani o'zgartirishning YAGONA yo'li."""
    result = await session.scalar(select(TestResult).where(TestResult.id == result_id).with_for_update())
    if result is None:
        raise ScanError("result_not_found")
    exam = await session.get(Exam, result.test_id)
    before = {"correct": result.correct, "wrong": result.wrong, "blank": result.blank,
              "multiple": result.multiple, "uncertain": result.uncertain, "rank": result.rank}
    rows = {r.q_no: r for r in (await session.execute(select(ScanAnswer).where(ScanAnswer.scan_id == result.scan_id))).scalars()}
    _apply_overrides(rows, overrides, admin_tg)
    key = await get_key(session, exam.id)
    g = grade({q: (r.status, r.value) for q, r in rows.items()}, key, FIELD_COUNT)
    result.correct, result.wrong, result.blank, result.multiple, result.uncertain, result.percent = (
        g.correct, g.wrong, g.blank, g.multiple, g.uncertain, g.percent)
    if exam.status == ExamStatus.FINISHED.value:
        allr = (await session.execute(select(TestResult).where(TestResult.test_id == exam.id))).scalars().all()
        ranks = assign_ranks([(r.id, r.correct) for r in allr])
        for r in allr:
            r.rank = ranks[r.id]
    await session.flush()
    await rasch_svc.mark_stale(session, exam.id)
    after = {"correct": result.correct, "wrong": result.wrong, "blank": result.blank,
             "multiple": result.multiple, "uncertain": result.uncertain, "rank": result.rank, "overrides": overrides}
    return before, after
