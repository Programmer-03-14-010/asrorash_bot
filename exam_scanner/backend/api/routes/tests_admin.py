from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import current_user, get_session, require_admin
from backend.api.errors import http_error
from backend.core.config import Settings, get_settings
from backend.models import Exam, TestResult, TestResultFile, User
from backend.services import exams as exam_svc
from backend.services import export_runner
from backend.services import rasch_svc
from backend.services import scans as scan_svc
from omr import layout
from backend.services.students import audit

router = APIRouter(prefix="/api/admin", tags=["admin-tests"])
public = APIRouter(prefix="/api", tags=["tests"])


class ExamCreateIn(BaseModel):
    public_code: str = Field(pattern=r"^[0-9]{4}$")
    name: str = Field(min_length=2, max_length=120)


class AnswersIn(BaseModel):
    """answers kalitlari — maydon yorlig'i: '1'..'35' va '36a','36b',...,'45b'. 1–32: A–D, 33–35: A–F, (a)/(b): 'T'."""
    answers: dict[str, str | None]
    references: dict[str, str | None] = Field(default_factory=dict)
    replace: bool = False


def parse_labels(d: dict[str, object]) -> dict[int, object]:
    out: dict[int, object] = {}
    for k, v in d.items():
        try:
            out[layout.parse_label(k)] = v
        except (ValueError, IndexError):
            raise HTTPException(422, {"code": "invalid_label", "label": k}) from None
    return out


def key_out(key: dict[int, str]) -> dict[str, str]:
    return {layout.field_label(q).replace("(", "").replace(")", ""): v for q, v in sorted(key.items())}


class FinishIn(BaseModel):
    force: bool = False
    note: str | None = Field(default=None, max_length=500)


class ExportIn(BaseModel):
    kinds: list[str] = Field(default_factory=lambda: ["xlsx", "pdf"], max_length=3)


def exam_out(e: Exam, extra: dict | None = None) -> dict:
    return {"id": str(e.id), "public_code": e.public_code, "name": e.name, "status": e.status,
            "question_count": e.question_count, "field_count": layout.FIELD_COUNT, "created_at": e.created_at, "activated_at": e.activated_at,
            "finished_at": e.finished_at, **(extra or {})}


async def _exam(session: AsyncSession, exam_id: uuid.UUID, for_update: bool = False) -> Exam:
    try:
        return await exam_svc.get_exam(session, exam_id, for_update=for_update)
    except exam_svc.ExamError as e:
        raise http_error(e) from None


# ----------------------------------------------------------------- foydalanuvchi: test ID bo'yicha tekshirish
class LookupIn(BaseModel):
    code: str = Field(pattern=r"^[0-9]{4}$")


@public.post("/tests/lookup")
async def lookup_test(body: LookupIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    exam = await session.scalar(select(Exam).where(Exam.public_code == body.code))
    if exam is None:
        raise HTTPException(404, {"code": "exam_not_found"})
    if exam.status != "active":
        raise HTTPException(409, {"code": "exam_not_active", "status": exam.status})
    return {"id": str(exam.id), "public_code": exam.public_code, "name": exam.name, "question_count": exam.question_count}


# ----------------------------------------------------------------- admin: testlar
@router.post("/tests", status_code=201)
async def create_test(body: ExamCreateIn, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    try:
        exam = await exam_svc.create_exam(session, code=body.public_code, name=body.name.strip(), created_by=admin.id)
    except exam_svc.ExamError as e:
        raise http_error(e) from None
    await audit(session, admin_telegram_id=admin.telegram_id, action="test.create", entity="test", entity_id=exam.id,
                after={"public_code": exam.public_code, "name": exam.name})
    await session.commit()
    return exam_out(exam)


@router.get("/tests")
async def list_tests(status: str | None = Query(default=None, pattern="^(draft|active|finished|archived)$"),
                     limit: int = Query(default=30, ge=1, le=100), offset: int = Query(default=0, ge=0, le=100000),
                     admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    stmt = select(Exam)
    cnt = select(func.count()).select_from(Exam)
    if status:
        stmt, cnt = stmt.where(Exam.status == status), cnt.where(Exam.status == status)
    exams = (await session.execute(stmt.order_by(Exam.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    counts = {}
    if exams:
        rows = (await session.execute(select(TestResult.test_id, func.count()).where(TestResult.test_id.in_([e.id for e in exams])).group_by(TestResult.test_id))).all()
        counts = {tid: n for tid, n in rows}
    return {"total": await session.scalar(cnt), "items": [exam_out(e, {"results": counts.get(e.id, 0)}) for e in exams]}


@router.get("/tests/{exam_id}")
async def test_detail(exam_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    exam = await _exam(session, exam_id)
    key = await exam_svc.get_key(session, exam.id)
    summary = await scan_svc.scan_status_summary(session, exam.id)
    refs = await exam_svc.get_key_references(session, exam.id)
    return exam_out(exam, {"answers": key_out(key), "references": key_out(refs), "summary": summary})


@router.put("/tests/{exam_id}/answers")
async def put_answers(exam_id: uuid.UUID, body: AnswersIn, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    exam = await _exam(session, exam_id, for_update=True)
    try:
        key = await exam_svc.save_key(session, exam, parse_labels(body.answers), replace=body.replace,
                                      references=parse_labels(body.references))
    except exam_svc.ExamError as e:
        raise http_error(e) from None
    await audit(session, admin_telegram_id=admin.telegram_id, action="test.save_key", entity="test", entity_id=exam.id,
                after={"filled": len(key), "replace": body.replace})
    await session.commit()
    return {"filled": len(key), "total": layout.FIELD_COUNT, "answers": key_out(key)}


@router.post("/tests/{exam_id}/activate")
async def activate_test(exam_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    exam = await _exam(session, exam_id, for_update=True)
    try:
        await exam_svc.activate(session, exam)
    except exam_svc.ExamError as e:
        raise http_error(e) from None
    await audit(session, admin_telegram_id=admin.telegram_id, action="test.activate", entity="test", entity_id=exam.id)
    await session.commit()
    return exam_out(exam)


class RenameIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@router.put("/tests/{exam_id}/name")
async def rename_test(exam_id: uuid.UUID, body: RenameIn, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    exam = await _exam(session, exam_id, for_update=True)
    before = exam.name
    exam.name = body.name.strip()
    await audit(session, admin_telegram_id=admin.telegram_id, action="test.rename", entity="test", entity_id=exam.id,
                before={"name": before}, after={"name": exam.name})
    await session.commit()
    return exam_out(exam)


@router.post("/tests/{exam_id}/archive")
async def archive_test(exam_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    exam = await _exam(session, exam_id, for_update=True)
    await exam_svc.archive(session, exam)
    await audit(session, admin_telegram_id=admin.telegram_id, action="test.archive", entity="test", entity_id=exam.id)
    await session.commit()
    return exam_out(exam)


@router.get("/tests/{exam_id}/finish-summary")
async def finish_summary(exam_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    exam = await _exam(session, exam_id)
    return {"status": exam.status, **await scan_svc.scan_status_summary(session, exam.id)}


@router.post("/tests/{exam_id}/finish")
async def finish_test(exam_id: uuid.UUID, body: FinishIn, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    exam = await _exam(session, exam_id, for_update=True)
    try:
        summary = await scan_svc.finish_exam(session, exam, force=body.force, note=body.note)
    except scan_svc.ScanError as e:
        await session.rollback()
        raise http_error(e) from None
    if not summary.get("already_finished"):
        await audit(session, admin_telegram_id=admin.telegram_id, action="test.finish", entity="test", entity_id=exam.id,
                    after={"forced": summary.get("forced", False), "note": body.note, "summary": summary})
    rasch_info = None
    if not summary.get("already_finished"):
        try:   # Rasch ni yakunlashda avtomatik hisoblaymiz; xato yakunlashni to'xtatmaydi
            async with session.begin_nested():
                rasch_info = await rasch_svc.run_rasch(session, exam, admin_tg=admin.telegram_id)
        except rasch_svc.RaschError as e:
            rasch_info = {"skipped": e.code, **e.extra}
    await session.commit()
    return {"exam": exam_out(exam), "summary": summary, "rasch": rasch_info}


@router.get("/tests/{exam_id}/results")
async def test_results(exam_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    exam = await _exam(session, exam_id)
    await rasch_svc.ensure_fresh(session, exam)
    rows, results, summary = await scan_svc.build_result_rows(session, exam)
    return {"exam": exam_out(exam), "stats": summary,
            "pending": await scan_svc.scan_status_summary(session, exam.id),
            "items": [{"result_id": res.id, "rank": r.rank, "student_code": r.student_code, "full_name": r.full_name,
                       "correct": r.correct, "wrong": r.wrong, "blank": r.blank, "uncertain": r.uncertain,
                       "multiple": r.multiple, "percent": r.percent, "scan_id": str(res.scan_id), "status": res.status,
                       "mcq_correct": r.mcq_correct, "open_correct": r.open_correct,
                       "rasch_theta": res.rasch_theta, "rasch_score": res.rasch_score, "score": r.score, "approx": r.approx,
                       "level": r.level}
                      for r, res in zip(rows, results)]}


@router.get("/tests/{exam_id}/scans")
async def test_scans(exam_id: uuid.UUID, status: str | None = None, limit: int = Query(default=50, ge=1, le=200),
                     offset: int = Query(default=0, ge=0, le=100000),
                     admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    from backend.models import StudentScan  # noqa: PLC0415
    stmt = select(StudentScan).where(StudentScan.test_id == exam_id)
    if status:
        stmt = stmt.where(StudentScan.status == status)
    scans = (await session.execute(stmt.order_by(StudentScan.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    return {"items": [{"id": str(s.id), "status": s.status, "source": s.source, "student_id": s.student_id,
                       "id_read": s.id_read, "attempt_no": s.attempt_no, "created_at": s.created_at,
                       "error": s.error_message} for s in scans]}


# ----------------------------------------------------------------- Rasch
@router.post("/tests/{exam_id}/rasch")
async def compute_rasch(exam_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    exam = await _exam(session, exam_id, for_update=True)
    try:
        info = await rasch_svc.run_rasch(session, exam, admin_tg=admin.telegram_id)
    except rasch_svc.RaschError as e:
        await session.rollback()
        raise http_error(e) from None
    await audit(session, admin_telegram_id=admin.telegram_id, action="test.rasch", entity="test", entity_id=exam.id, after=info)
    await session.commit()
    return info


@router.get("/tests/{exam_id}/rasch")
async def get_rasch(exam_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    await _exam(session, exam_id)
    data = await rasch_svc.latest_run(session, exam_id)
    if data is None:
        raise HTTPException(404, {"code": "rasch_not_computed"})
    return data


# ----------------------------------------------------------------- eksport
@router.post("/tests/{exam_id}/exports")
async def create_exports(exam_id: uuid.UUID, body: ExportIn, admin: User = Depends(require_admin),
                         session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    kinds = list(dict.fromkeys(body.kinds))
    if not kinds or any(k not in export_runner.KINDS for k in kinds):
        raise HTTPException(422, {"code": "bad_kind"})
    exam = await _exam(session, exam_id)
    ctx = await export_runner.build_context(session, exam)
    out = []
    for kind in kinds:
        rec = await export_runner.create_export(session, exam=exam, kind=kind, admin_tg=admin.telegram_id, settings=settings, ctx=ctx)
        out.append({"id": rec.id, "kind": kind, "name": Path(rec.path).name, "size": rec.size_bytes})
    await audit(session, admin_telegram_id=admin.telegram_id, action="test.export", entity="test", entity_id=exam.id,
                after={"kinds": kinds, "finished": exam.status == "finished"})
    await session.commit()
    return {"files": out}


@router.get("/tests/{exam_id}/exports")
async def list_exports(exam_id: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(TestResultFile).where(TestResultFile.test_id == exam_id).order_by(TestResultFile.id.desc()))).scalars().all()
    return {"items": [{"id": r.id, "kind": r.kind, "name": Path(r.path).name, "size": r.size_bytes, "created_at": r.created_at} for r in rows]}


async def _file(session: AsyncSession, file_id: int) -> TestResultFile:
    rec = await session.get(TestResultFile, file_id)
    if rec is None or not Path(rec.path).is_file():
        raise HTTPException(404, {"code": "file_not_found"})
    return rec


_MIME = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "csv": "text/csv", "pdf": "application/pdf"}


@router.get("/exports/{file_id}/download")
async def download_export(file_id: int, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rec = await _file(session, file_id)
    return FileResponse(rec.path, media_type=_MIME[rec.kind], filename=Path(rec.path).name)


@router.post("/exports/{file_id}/send-telegram")
async def send_export_to_telegram(file_id: int, admin: User = Depends(require_admin),
                                  session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    import httpx  # noqa: PLC0415
    rec = await _file(session, file_id)
    path = Path(rec.path)
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(f"https://api.telegram.org/bot{settings.bot_token}/sendDocument",
                                 data={"chat_id": str(admin.telegram_id)},
                                 files={"document": (path.name, path.read_bytes(), _MIME[rec.kind])})
    if resp.status_code != 200:
        raise HTTPException(502, {"code": "telegram_send_failed"})
    return {"sent": True}
