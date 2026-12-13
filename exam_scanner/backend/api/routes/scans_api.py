from __future__ import annotations

import asyncio
import logging
import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import current_user, get_session, require_admin
from backend.api.errors import http_error
from backend.core.config import Settings, get_settings
from backend.core.ratelimit import rate_limit
from backend.models import Exam, ScanAnswer, ScanReviewQueue, Student, StudentScan, TestResult, User
from backend.services import scans as scan_svc
from backend.services.images import ImageRejected, store_scan_image
from backend.services.students import audit
from backend.services import rasch_svc
from backend.services.grading import field_is_correct
from rasch import FEW_PERSONS, display_score, level_for
from omr import layout

log = logging.getLogger("api.scans")
router = APIRouter(prefix="/api", tags=["scans"])
admin_router = APIRouter(prefix="/api/admin", tags=["admin-review"])

_IDEM = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


REASON_TEXT = {  # foydalanuvchiga ko'rsatiladigan tushunarli sabablar
    "markers_not_found": "Titul burchaklaridagi qora kvadratlar topilmadi. Varaqni to'liq ramkaga oling.",
    "cropped": "Titulning burchagi kesilib qolgan. Varaqni to'liq ko'rinadigan qilib suratga oling.",
    "blurry": "Rasm xira. Telefonni qimirlatmasdan, fokus tushgach oling.",
    "too_dark": "Rasm juda qorong'i. Yorug'roq joyda oling.",
    "low_resolution": "Rasm o'lchami juda kichik. Kamerani yuqori sifatga qo'ying.",
    "template_mismatch": "Bu titul varag'iga o'xshamaydi yoki juda qiyshiq. Qayta oling.",
    "student_id_unreadable": "O'quvchi ID (4 xonali) aniq o'qilmadi.",
    "unknown_student_id": "Tituldagi 4 xonali ID bazada topilmadi.",
    "duplicate_submission": "Bu o'quvchi uchun shu testda natija allaqachon bor. Yangi titulni qabul qilsangiz, eskisi almashtiriladi.",
    "id_mismatch_with_account": "Tituldagi ID sizning ID raqamingizga mos kelmadi.",
    "name_mismatch": "Titulda yozilgan ism ro'yxatdan o'tgan ismga mos kelmadi.",
    "poor_image_suspected": "Rasm sifati past: ko'p javob aniqlanmadi.",
    "exam_not_active": "Test faol emas.",
}


def explain(codes: list[str]) -> list[dict]:
    out = []
    for c in codes:
        base = c.split(":")[0]
        text = REASON_TEXT.get(base)
        if base == "uncertain_answers":
            text = f"{c.split(':')[1]} ta maydon aniq emas (admin tekshiradi)."
        elif base == "multiple_marks":
            text = f"{c.split(':')[1]} ta savolda bir nechta doira belgilangan."
        out.append({"code": c, "text": text or c})
    return out


# ------------------------------------------------------------------------------- yuklash
@router.post("/scans", status_code=202, dependencies=[Depends(rate_limit("scan", 30, 60))])
async def upload_scan(
    request: Request,
    test_code: str = Form(pattern=r"^[0-9]{4}$"),
    image: UploadFile = File(...),
    idempotency_key: str = Header(alias="Idempotency-Key"),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
):
    if not _IDEM.fullmatch(idempotency_key):
        raise HTTPException(422, {"code": "bad_idempotency_key"})
    clen = request.headers.get("content-length")
    if clen and clen.isdigit() and int(clen) > settings.max_upload_bytes + 64 * 1024:
        raise HTTPException(413, {"code": "file_too_large"})

    exam = await session.scalar(select(Exam).where(Exam.public_code == test_code))
    if exam is None:
        raise HTTPException(404, {"code": "exam_not_found"})
    if exam.status != "active":
        raise HTTPException(409, {"code": "exam_not_active"})

    data = await image.read(settings.max_upload_bytes + 1)
    try:
        stored = await asyncio.to_thread(store_scan_image, data, settings.storage_dir,
                                         max_bytes=settings.max_upload_bytes, max_side=settings.scan_max_side)
    except ImageRejected as e:
        raise HTTPException(413 if e.code == "file_too_large" else 415 if e.code == "unsupported_format" else 422, {"code": e.code}) from None

    scan, created = await scan_svc.create_scan(
        session, exam=exam, scanned_by=user.id, source="admin",
        student_id=None, idempotency_key=idempotency_key, image_path=str(stored.path))
    await session.commit()
    if not created:
        stored.path.unlink(missing_ok=True)  # takroriy yuklash: ortiqcha fayl o'chiriladi
        return {"id": str(scan.id), "status": scan.status, "duplicate": True}

    try:
        await request.app.state.arq.enqueue_job("process_scan", str(scan.id))
    except Exception:  # noqa: BLE001
        log.exception("enqueue_failed")
        scan.status, scan.error_message = "FAILED", "enqueue_failed"
        await session.commit()
        raise HTTPException(503, {"code": "queue_unavailable"}) from None
    return {"id": str(scan.id), "status": scan.status, "duplicate": False}


# ------------------------------------------------------------------------------- holat / natija
async def _scan_view(session: AsyncSession, scan: StudentScan, *, full: bool) -> dict:
    exam = await session.get(Exam, scan.test_id)
    reasons: list[str] = []
    if scan.error_message:
        reasons = scan.error_message.split(",")
    q = (await session.execute(select(ScanReviewQueue).where(ScanReviewQueue.scan_id == scan.id).order_by(ScanReviewQueue.id.desc()))).scalars().first()
    if q and q.details:
        reasons = q.details.get("reasons", reasons)

    result = None
    if scan.status in ("AUTO_OK", "CONFIRMED") and scan.student_id:
        await rasch_svc.ensure_fresh(session, exam)
        persons = await session.scalar(select(func.count()).select_from(TestResult).where(TestResult.test_id == scan.test_id))
        res = await session.scalar(select(TestResult).where(TestResult.test_id == scan.test_id, TestResult.student_id == scan.student_id))
        if res and res.scan_id == scan.id:
            student = await session.get(Student, res.student_id)
            reveal = full or exam.status == "finished"
            answers = (await session.execute(select(ScanAnswer).where(ScanAnswer.scan_id == scan.id).order_by(ScanAnswer.q_no))).scalars().all()
            from backend.services.exams import get_key  # noqa: PLC0415
            full_key = await get_key(session, exam.id)
            key = full_key if reveal else {}
            sec = [0, 0]   # 1–35 / 36–45 bo'yicha to'g'ri javoblar (kalitni oshkor qilmaydi, faqat son)
            for a in answers:
                if a.q_no in full_key and field_is_correct(a.q_no, a.status, a.value, full_key[a.q_no]):
                    sec[0 if layout.is_mcq(a.q_no) else 1] += 1
            score, approx = display_score(res.rasch_score, res.correct, res.total_questions, persons)
            result = {
                "score": score, "approx": approx,
                "mcq_correct": sec[0], "mcq_total": layout.MCQ_COUNT, "open_correct": sec[1], "open_total": len(layout.OPEN_FIELDS),
                "rasch_theta": res.rasch_theta, "rasch_score": res.rasch_score,
                "level": level_for(score), "participants": persons, "few_persons": persons < FEW_PERSONS,
                "student_name": student.full_name, "student_code": student.student_code, "test_code": exam.public_code,
                "total": res.total_questions, "correct": res.correct, "wrong": res.wrong, "blank": res.blank,
                "multiple": res.multiple, "uncertain": res.uncertain, "percent": float(res.percent),
                "rank": res.rank if res.status == "final" else None, "final": res.status == "final",
                # To'g'ri javoblar faqat test yakunlangach (yoki admin uchun) ochiladi: kalit boshqalarga oshkor bo'lmasin
                "table": [{"q": a.q_no, "label": layout.field_label(a.q_no), "question": layout.field_to_question(a.q_no)[0],
                           "part": layout.field_to_question(a.q_no)[1] or None, "status": a.status, "value": a.value,
                           "correct": key.get(a.q_no) if reveal else None,
                           "is_correct": field_is_correct(a.q_no, a.status, a.value, key[a.q_no]) if reveal and a.q_no in key else None}
                          for a in answers],
                "key_revealed": reveal,
            }
    return {"id": str(scan.id), "status": scan.status, "attempt_no": scan.attempt_no, "test_code": exam.public_code, "test_name": exam.name,
            "reasons": explain(reasons), "result": result, "created_at": scan.created_at}


@router.get("/scans/{scan_id}")
async def get_scan(scan_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session),
                   settings: Settings = Depends(get_settings)):
    scan = await session.get(StudentScan, scan_id)
    if scan is None:
        raise HTTPException(404, {"code": "scan_not_found"})
    return await _scan_view(session, scan, full=True)


# ------------------------------------------------------------------------------- admin review
class ResolveIn(BaseModel):
    student_code: str | None = Field(default=None, pattern=r"^[1-9][0-9]{3}$")   # 4 xonali ID (1000–9999)
    overrides: dict[str, str] = Field(default_factory=dict)   # kalit: maydon yorlig'i ('7', '36a', '45b'); qiymat: A–F | T | BLANK | MULTIPLE_MARK
    note: str | None = Field(default=None, max_length=500)


class CorrectIn(BaseModel):
    overrides: dict[str, str] = Field(min_length=1)
    reason: str = Field(min_length=5, max_length=500)


def _overrides(d: dict[str, str]) -> dict[int, str]:
    out: dict[int, str] = {}
    for k, v in d.items():
        try:
            out[layout.parse_label(k)] = v
        except (ValueError, IndexError):
            raise HTTPException(422, {"code": "invalid_label", "label": k}) from None
    return out


@admin_router.get("/review")
async def review_queue(test_id: uuid.UUID | None = None, limit: int = 50, offset: int = 0,
                       admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    limit, offset = max(1, min(limit, 100)), max(0, offset)
    stmt = select(StudentScan, Exam.public_code, Exam.name).join(Exam, Exam.id == StudentScan.test_id).where(StudentScan.status == "NEEDS_REVIEW")
    if test_id:
        stmt = stmt.where(StudentScan.test_id == test_id)
    rows = (await session.execute(stmt.order_by(StudentScan.created_at).limit(limit).offset(offset))).all()
    items = []
    for s, code, tname in rows:
        q = (await session.execute(select(ScanReviewQueue).where(ScanReviewQueue.scan_id == s.id).order_by(ScanReviewQueue.id.desc()))).scalars().first()
        stu = await session.get(Student, s.student_id) if s.student_id else None
        if stu is None and s.id_read:
            stu = await session.scalar(select(Student).where(Student.student_code == s.id_read))
        items.append({"id": str(s.id), "test_code": code, "test_name": tname, "student_name": stu.full_name if stu else None, "id_read": s.id_read, "source": s.source,
                      "reasons": explain((q.details or {}).get("reasons", []) if q else []), "created_at": s.created_at})
    return {"items": items}


@admin_router.get("/scans/{scan_id}")
async def admin_scan_detail(scan_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    scan = await session.get(StudentScan, scan_id)
    if scan is None:
        raise HTTPException(404, {"code": "scan_not_found"})
    view = await _scan_view(session, scan, full=True)
    answers = (await session.execute(select(ScanAnswer).where(ScanAnswer.scan_id == scan.id).order_by(ScanAnswer.q_no))).scalars().all()
    student = await session.get(Student, scan.student_id) if scan.student_id else None
    view.update({
        "id_read": scan.id_read, "ocr_name": scan.ocr_name, "ocr_match_score": scan.ocr_match_score,
        "student": {"id": student.id, "code": student.student_code, "name": student.full_name} if student else None,
        "quality": scan.quality_metrics, "has_sheet": bool((scan.quality_metrics or {}).get("sheet")),
        "answers": [{"q": a.q_no, "label": layout.field_label(a.q_no), "status": a.status, "value": a.value, "confidence": a.confidence,
                     "fills": a.fill_ratios, "original_status": a.original_status} for a in answers],
    })
    return view


@admin_router.post("/scans/{scan_id}/resolve")
async def resolve(scan_id: uuid.UUID, body: ResolveIn, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    scan = await session.scalar(select(StudentScan).where(StudentScan.id == scan_id).with_for_update())
    if scan is None:
        raise HTTPException(404, {"code": "scan_not_found"})
    exam = await session.get(Exam, scan.test_id)
    try:
        res = await scan_svc.resolve_scan(session, scan=scan, exam=exam, admin_tg=admin.telegram_id,
                                          student_code=body.student_code, overrides=_overrides(body.overrides))
    except scan_svc.ScanError as e:
        await session.rollback()
        raise http_error(e) from None
    await audit(session, admin_telegram_id=admin.telegram_id, action="scan.resolve", entity="scan", entity_id=scan.id,
                after={"student_id": scan.student_id, "overrides": _overrides(body.overrides), "note": body.note, "correct": res.correct})
    await session.commit()
    return {"status": scan.status, "correct": res.correct}


@admin_router.post("/scans/{scan_id}/reject")
async def reject(scan_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    scan = await session.scalar(select(StudentScan).where(StudentScan.id == scan_id).with_for_update())
    if scan is None:
        raise HTTPException(404, {"code": "scan_not_found"})
    try:
        await scan_svc.reject_scan(session, scan=scan, admin_tg=admin.telegram_id)
    except scan_svc.ScanError as e:
        await session.rollback()
        raise http_error(e) from None
    await audit(session, admin_telegram_id=admin.telegram_id, action="scan.reject", entity="scan", entity_id=scan.id)
    await session.commit()
    return {"status": scan.status}


@admin_router.post("/results/{result_id}/correct")
async def correct(result_id: int, body: CorrectIn, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    try:
        before, after = await scan_svc.correct_result(session, result_id=result_id, admin_tg=admin.telegram_id, overrides=_overrides(body.overrides))
    except scan_svc.ScanError as e:
        await session.rollback()
        raise http_error(e) from None
    await audit(session, admin_telegram_id=admin.telegram_id, action="result.correct", entity="result", entity_id=result_id,
                before=before, after={**after, "reason": body.reason})
    await session.commit()
    return {"before": before, "after": after}


async def _image_response(session: AsyncSession, scan_id: uuid.UUID, kind: str):
    scan = await session.get(StudentScan, scan_id)
    if scan is None:
        raise HTTPException(404, {"code": "scan_not_found"})
    path = (scan.quality_metrics or {}).get("sheet") if kind == "sheet" else scan.image_path
    if not path or not Path(path).is_file():
        raise HTTPException(404, {"code": "file_not_found"})
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


@admin_router.get("/scans/{scan_id}/sheet.jpg")
async def sheet_image(scan_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    return await _image_response(session, scan_id, "sheet")


@admin_router.get("/scans/{scan_id}/original.jpg")
async def original_image(scan_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    return await _image_response(session, scan_id, "original")
