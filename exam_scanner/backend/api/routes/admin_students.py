from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import get_session, require_admin
from backend.core.validators import is_valid_student_code, normalize_full_name
from backend.models import Student, User
from backend.schemas.students import AssignCodeIn, StudentCreateIn, StudentListOut, StudentOut
from backend.services.students import (
    CodeAlreadyAssigned, CodeSpaceExhausted, CodeTaken, InvalidCode, StudentNotFound, assign_student_code, audit,
    create_student_without_telegram, create_students_bulk, students_csv_bytes,
)

router = APIRouter(prefix="/api/admin/students", tags=["admin-students"])


def _out(student: Student, telegram_id: int | None, phone: str | None) -> StudentOut:
    return StudentOut(
        id=student.id,
        full_name=student.full_name,
        student_code=student.student_code,
        telegram_id=telegram_id,
        phone=phone,
    )


@router.get("", response_model=StudentListOut)
async def list_students(
    q: str | None = Query(default=None, max_length=100),
    unassigned: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> StudentListOut:
    conditions = []
    if unassigned:
        conditions.append(Student.student_code.is_(None))
    if q:
        q = q.strip()
        like = Student.full_name.icontains(q, autoescape=True)
        conditions.append(or_(like, Student.student_code == q) if is_valid_student_code(q) else like)

    base = select(Student, User.telegram_id, User.phone).outerjoin(User, Student.user_id == User.id)
    count_stmt = select(func.count()).select_from(Student)
    for cond in conditions:
        base = base.where(cond)
        count_stmt = count_stmt.where(cond)

    total = await session.scalar(count_stmt)
    rows = (await session.execute(base.order_by(Student.id.desc()).limit(limit).offset(offset))).all()
    return StudentListOut(total=total or 0, items=[_out(s, tg, ph) for s, tg, ph in rows])


class BulkIn(BaseModel):
    names: list[str] = Field(min_length=1, max_length=500)


@router.post("/bulk", status_code=status.HTTP_201_CREATED)
async def create_students_bulk_route(body: BulkIn, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    """Bir necha o'quvchini birdan qo'shish (har bir qator = bitta ism-familiya). Har biriga avtomatik 4 xonali ID beriladi."""
    try:
        created = await create_students_bulk(session, names=body.names, admin_telegram_id=admin.telegram_id)
    except CodeSpaceExhausted:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "id_space_exhausted") from None
    skipped = len(body.names) - len(created)
    await audit(session, admin_telegram_id=admin.telegram_id, action="student.bulk_create", entity="student",
                after={"count": len(created), "skipped": skipped})
    await session.commit()
    return {"created": [{"id": s.id, "full_name": s.full_name, "student_code": s.student_code} for s in created], "skipped": skipped}


@router.get("/export.csv")
async def export_students_csv(admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    """O'quvchilar va ularning 4 xonali ID lari (o'quvchilarga ID tarqatish uchun)."""
    from fastapi.responses import Response  # noqa: PLC0415
    return Response(await students_csv_bytes(session), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="oquvchilar_id.csv"'})


@router.post("", response_model=StudentOut, status_code=status.HTTP_201_CREATED)
async def create_student(
    body: StudentCreateIn,
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> StudentOut:
    """Telefoni yo'q o'quvchi uchun (admin skanerlaydi). Telegramga bog'lanmagan."""
    try:
        name = normalize_full_name(body.full_name)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid_name") from None

    student = await create_student_without_telegram(session, full_name=name)
    try:
        await assign_student_code(
            session, student_id=student.id, admin_telegram_id=admin.telegram_id, code=body.student_code
        )
    except CodeTaken:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "code_taken") from None
    await audit(
        session, admin_telegram_id=admin.telegram_id, action="student.create",
        entity="student", entity_id=student.id, after={"full_name": name, "student_code": student.student_code},
    )
    await session.commit()
    return _out(student, None, None)


@router.post("/{student_id}/code", response_model=StudentOut)
async def give_code(
    student_id: int,
    body: AssignCodeIn,
    admin: User = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
) -> StudentOut:
    try:
        student = await assign_student_code(
            session, student_id=student_id, admin_telegram_id=admin.telegram_id, code=body.student_code
        )
    except StudentNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "student_not_found") from None
    except CodeAlreadyAssigned:
        raise HTTPException(status.HTTP_409_CONFLICT, "code_already_assigned") from None
    except CodeTaken:
        raise HTTPException(status.HTTP_409_CONFLICT, "code_taken") from None
    except InvalidCode:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid_code") from None

    await audit(
        session, admin_telegram_id=admin.telegram_id, action="student.assign_code",
        entity="student", entity_id=student.id, after={"student_code": student.student_code},
    )
    await session.commit()
    row = (
        await session.execute(
            select(User.telegram_id, User.phone).where(User.id == student.user_id)
        )
    ).first()
    return _out(student, row[0] if row else None, row[1] if row else None)
