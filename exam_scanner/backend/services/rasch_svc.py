"""Rasch hisob-kitobini bazaga ulash: natijalarni yig'ish -> rasch.fit_rasch -> saqlash.

Hisoblash algoritmi `rasch/` paketida (framework'siz); bu yerda faqat ma'lumot yig'ish va saqlash.
"""
from __future__ import annotations

import uuid

import numpy as np
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import Exam, RaschItem, RaschPerson, RaschRun, ScanAnswer, TestResult
from backend.services.exams import get_key
from backend.services.grading import grade
from omr.layout import ALL_FIELDS, FIELD_COUNT, field_label
from rasch import fit_rasch, level_for, scale_scores

MIN_RESULTS = 2


class RaschError(Exception):
    def __init__(self, code: str, extra: dict | None = None):
        super().__init__(code)
        self.code, self.extra = code, extra or {}


def _f(x) -> float | None:
    return None if x is None or not np.isfinite(x) else float(x)


async def collect_matrix(session: AsyncSession, exam: Exam) -> tuple[np.ndarray, list[TestResult]]:
    """(o'quvchilar x 55 maydon) matritsa: to'g'ri=1, xato/bo'sh/ko'p=0, noaniq=NaN. Kalit to'liq bo'lishi shart."""
    key = await get_key(session, exam.id)
    if set(key) != set(ALL_FIELDS):
        raise RaschError("answer_key_incomplete")
    results = (await session.execute(select(TestResult).where(TestResult.test_id == exam.id).order_by(TestResult.student_id))).scalars().all()
    if len(results) < MIN_RESULTS:
        raise RaschError("not_enough_results", {"have": len(results), "need": MIN_RESULTS})
    scan_ids = [r.scan_id for r in results]
    rows = (await session.execute(select(ScanAnswer.scan_id, ScanAnswer.q_no, ScanAnswer.status, ScanAnswer.value)
                                  .where(ScanAnswer.scan_id.in_(scan_ids)))).all()
    by_scan: dict[uuid.UUID, dict[int, tuple[str, str | None]]] = {}
    for sid, q, st, v in rows:
        by_scan.setdefault(sid, {})[q] = (st, v)
    X = np.full((len(results), FIELD_COUNT), np.nan)
    for i, r in enumerate(results):
        resp = grade(by_scan[r.scan_id], key, FIELD_COUNT).responses()
        for q, v in resp.items():
            X[i, q - 1] = np.nan if v is None else float(v)
    return X, list(results)


async def run_rasch(session: AsyncSession, exam: Exam, *, admin_tg: int | None) -> dict:
    X, results = await collect_matrix(session, exam)
    res = fit_rasch(X)
    ref = res.theta[~res.person_extreme & ~np.isnan(res.theta)]
    scaled = scale_scores(res.theta, ref)

    run = RaschRun(test_id=exam.id, created_by=admin_tg, n_persons=len(results), n_items=FIELD_COUNT,
                   n_persons_used=int((~res.person_extreme).sum()), n_items_used=int((~res.item_extreme).sum()),
                   converged=bool(res.converged), iterations=int(res.iterations), reliability=res.reliability,
                   warnings={"items": res.warnings})
    session.add(run)
    await session.flush()
    for k, q in enumerate(ALL_FIELDS):
        session.add(RaschItem(run_id=run.id, q_no=q, difficulty=_f(res.difficulty[k]), se=_f(res.difficulty_se[k]),
                              n_valid=int(res.item_n[k]), p_value=_f(res.item_p[k]), infit=_f(res.item_infit[k]),
                              outfit=_f(res.item_outfit[k]), note="extreme" if res.item_extreme[k] else None))
    for i, r in enumerate(results):
        theta, se, sc = _f(res.theta[i]), _f(res.theta_se[i]), _f(scaled[i])
        session.add(RaschPerson(run_id=run.id, student_id=r.student_id, raw_score=int(res.raw_score[i]),
                                n_answered=int(res.n_answered[i]), theta=theta, se=se, scaled=sc,
                                infit=_f(res.person_infit[i]), outfit=_f(res.person_outfit[i])))
        await session.execute(update(TestResult).where(TestResult.id == r.id)
                              .values(rasch_theta=theta, rasch_se=se, rasch_score=sc))
    await session.flush()
    return {"run_id": run.id, "persons": len(results), "converged": run.converged, "iterations": run.iterations,
            "reliability": run.reliability, "warnings": res.warnings,
            "items_estimated": run.n_items_used, "persons_estimated": run.n_persons_used}


async def mark_stale(session: AsyncSession, exam_id: uuid.UUID) -> None:
    """Natijalar o'zgardi (yangi skan yoki tuzatish): T-ball guruhga nisbiy, shuning uchun HAMMANING balli eskiradi."""
    await session.execute(update(TestResult).where(TestResult.test_id == exam_id)
                          .values(rasch_theta=None, rasch_se=None, rasch_score=None))


async def ensure_fresh(session: AsyncSession, exam: Exam) -> None:
    """Ball/daraja ko'rsatilishi yoki faylga yozilishidan oldin chaqiriladi: eskirgan bo'lsa qayta hisoblaydi (commit qiladi)."""
    stale = select(TestResult.id).where(TestResult.test_id == exam.id, TestResult.rasch_theta.is_(None)).limit(1)
    if await session.scalar(stale) is None:
        return
    await session.execute(select(Exam.id).where(Exam.id == exam.id).with_for_update())   # parallel hisobdan himoya
    if await session.scalar(stale) is not None:
        try:
            await run_rasch(session, exam, admin_tg=None)
        except RaschError:      # masalan, hali 2 tadan kam natija: daraja "—" bo'lib turadi
            pass
    await session.commit()


async def latest_run(session: AsyncSession, exam_id: uuid.UUID) -> dict | None:
    run = await session.scalar(select(RaschRun).where(RaschRun.test_id == exam_id).order_by(RaschRun.id.desc()).limit(1))
    if run is None:
        return None
    items = (await session.execute(select(RaschItem).where(RaschItem.run_id == run.id).order_by(RaschItem.q_no))).scalars().all()
    persons = (await session.execute(select(RaschPerson).where(RaschPerson.run_id == run.id)
                                     .order_by(RaschPerson.theta.desc().nulls_last()))).scalars().all()
    return {
        "run_id": run.id, "created_at": run.created_at, "converged": run.converged, "iterations": run.iterations,
        "reliability": run.reliability, "persons": run.n_persons, "persons_estimated": run.n_persons_used,
        "items_estimated": run.n_items_used, "warnings": (run.warnings or {}).get("items", []),
        "items": [{"field": it.q_no, "label": field_label(it.q_no), "difficulty": it.difficulty, "se": it.se,
                   "p_value": it.p_value, "n_valid": it.n_valid, "infit": it.infit, "outfit": it.outfit, "note": it.note}
                  for it in items],
        "persons_list": [{"student_id": p.student_id, "raw_score": p.raw_score, "n_answered": p.n_answered,
                          "theta": p.theta, "se": p.se, "scaled": p.scaled,
                          "level": level_for(p.scaled)} for p in persons],
    }
