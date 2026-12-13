"""Xavfsiz migratsiya: 90 savollik / 6 xonali ID  ->  45 savol (55 maydon) / 4 xonali ID + Rasch jadvallari.

HECH NARSA O'CHIRILMAYDI:
  * eski 6 xonali o'quvchi ID lari `students.legacy_student_code` ga ko'chiriladi, har bir o'quvchiga yangi unikal 4 xonali ID beriladi;
  * eski ID lar zaxira jadvalida ham saqlanadi: `students_id_backup_v1`;
  * eski 90 savollik testlar, kalitlar, skanlar va natijalar qatorlari o'zgarmaydi (yangi cheklovlar ularga NOT VALID qo'llanadi);
  * eski formatdagi QORALAMA/FAOL testlar yangi titul bilan skanerlab bo'lmasligi uchun 'archived' qilinadi (yakunlanganlar tegilmaydi).
Hammasi BITTA tranzaksiyada: xato bo'lsa to'liq bekor qilinadi. Qayta ishga tushirish xavfsiz (idempotent).

Ishga tushirish (avval bazani zaxiralang: scripts/backup.sh):
    python -m database.migrate_to_v2            # haqiqiy
    python -m database.migrate_to_v2 --dry-run  # hammasini bajarib, oxirida bekor qiladi (sinov)
"""
from __future__ import annotations

import asyncio
import secrets
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

ID_MIN, ID_MAX = 1000, 9999

COMPUTED_Q = "CASE WHEN q_no <= 35 THEN q_no ELSE 36 + (q_no - 36) / 2 END"
COMPUTED_P = "CASE WHEN q_no <= 35 THEN '' WHEN (q_no - 36) % 2 = 0 THEN 'a' ELSE 'b' END"


async def _has_col(c, table: str, col: str) -> bool:
    return bool(await c.scalar(text(
        "SELECT 1 FROM information_schema.columns WHERE table_name=:t AND column_name=:c"), {"t": table, "c": col}))


async def _has_con(c, table: str, name: str) -> bool:
    return bool(await c.scalar(text(
        "SELECT 1 FROM pg_constraint WHERE conname=:n AND conrelid=to_regclass(:t)"), {"n": name, "t": table}))


async def migrate(url: str, dry_run: bool = False) -> dict:
    engine = create_async_engine(url)
    report: dict = {}
    async with engine.connect() as c:
        trans = await c.begin()
        try:
            # ---------------------------------------------------------------- 1) 4 xonali ID
            await c.execute(text("CREATE TABLE IF NOT EXISTS students_id_backup_v1 AS SELECT id, student_code, now() AS backed_up_at FROM students"))
            if not await _has_col(c, "students", "legacy_student_code"):
                await c.execute(text("ALTER TABLE students ADD COLUMN legacy_student_code VARCHAR(6)"))
                await c.execute(text("ALTER TABLE students ADD CONSTRAINT uq_students_legacy_student_code UNIQUE (legacy_student_code)"))
            await c.execute(text("ALTER TABLE students DROP CONSTRAINT IF EXISTS ck_students_student_code_format"))
            await c.execute(text("ALTER TABLE students DROP CONSTRAINT IF EXISTS ck_students_legacy_code_format"))
            # 6 xonali (yoki yangi formatga mos kelmaydigan) kodlarni legacy ustunga ko'chiramiz
            moved = await c.execute(text(
                "UPDATE students SET legacy_student_code = student_code, student_code = NULL, code_assigned_at = NULL, code_assigned_by = NULL "
                "WHERE student_code IS NOT NULL AND student_code !~ '^[1-9][0-9]{3}$' AND student_code ~ '^[0-9]{6}$'"))
            report["legacy_ids_moved"] = moved.rowcount
            bad = await c.scalar(text("SELECT count(*) FROM students WHERE student_code IS NOT NULL AND student_code !~ '^[1-9][0-9]{3}$'"))
            if bad:
                raise RuntimeError(f"kutilmagan formatdagi ID lar: {bad} ta — migratsiya to'xtatildi")
            await c.execute(text("ALTER TABLE students ALTER COLUMN student_code TYPE VARCHAR(4)"))
            used = {r[0] for r in await c.execute(text("SELECT student_code FROM students WHERE student_code IS NOT NULL"))}
            todo = [r[0] for r in await c.execute(text("SELECT id FROM students WHERE student_code IS NULL ORDER BY id"))]
            free = [str(n) for n in range(ID_MIN, ID_MAX + 1) if str(n) not in used]
            if len(todo) > len(free):
                raise RuntimeError(f"4 xonali ID yetmaydi: {len(todo)} ta o'quvchi, bo'sh ID {len(free)} ta (maks 9000)")
            for sid in todo:
                code = free.pop(secrets.randbelow(len(free)))
                await c.execute(text("UPDATE students SET student_code=:c, code_assigned_at=now() WHERE id=:i"), {"c": code, "i": sid})
            report["new_ids_assigned"] = len(todo)
            await c.execute(text("ALTER TABLE students ADD CONSTRAINT ck_students_student_code_format CHECK (student_code ~ '^[1-9][0-9]{3}$')"))
            await c.execute(text("ALTER TABLE students ADD CONSTRAINT ck_students_legacy_code_format CHECK (legacy_student_code IS NULL OR legacy_student_code ~ '^[0-9]{6}$')"))

            # ---------------------------------------------------------------- 2) testlar: 45 savol
            await c.execute(text("ALTER TABLE tests DROP CONSTRAINT IF EXISTS ck_tests_question_count_range"))
            await c.execute(text("ALTER TABLE tests DROP CONSTRAINT IF EXISTS ck_tests_question_count_45"))
            arch = await c.execute(text(
                "UPDATE tests SET status='archived', archived_at=now() WHERE question_count <> 45 AND status IN ('draft','active')"))
            report["legacy_tests_archived"] = arch.rowcount
            await c.execute(text("ALTER TABLE tests ADD CONSTRAINT ck_tests_question_count_45 "
                                 "CHECK (question_count = 45 OR status IN ('finished', 'archived'))"))
            await c.execute(text("ALTER TABLE tests ALTER COLUMN question_count SET DEFAULT 45"))
            report["legacy_tests_left_as_is"] = await c.scalar(text("SELECT count(*) FROM tests WHERE question_count <> 45"))

            # ---------------------------------------------------------------- 3) javob kaliti: 55 maydon
            for con in ("ck_test_answer_keys_correct_valid", "ck_test_answer_keys_q_no_range"):
                await c.execute(text(f"ALTER TABLE test_answer_keys DROP CONSTRAINT IF EXISTS {con}"))
            if not await _has_col(c, "test_answer_keys", "reference"):
                await c.execute(text("ALTER TABLE test_answer_keys ADD COLUMN reference VARCHAR(120)"))
            if not await _has_col(c, "test_answer_keys", "question_no"):
                await c.execute(text(f"ALTER TABLE test_answer_keys ADD COLUMN question_no SMALLINT GENERATED ALWAYS AS ({COMPUTED_Q}) STORED"))
                await c.execute(text(f"ALTER TABLE test_answer_keys ADD COLUMN part VARCHAR(1) GENERATED ALWAYS AS ({COMPUTED_P}) STORED"))
            await c.execute(text("ALTER TABLE test_answer_keys DROP CONSTRAINT IF EXISTS ck_test_answer_keys_correct_matches_field"))
            await c.execute(text("ALTER TABLE test_answer_keys ADD CONSTRAINT ck_test_answer_keys_correct_valid CHECK (correct IN ('A','B','C','D','E','F','T','N')) NOT VALID"))
            await c.execute(text("ALTER TABLE test_answer_keys ADD CONSTRAINT ck_test_answer_keys_q_no_range CHECK (q_no BETWEEN 1 AND 55) NOT VALID"))
            await c.execute(text(
                "ALTER TABLE test_answer_keys ADD CONSTRAINT ck_test_answer_keys_correct_matches_field CHECK ("
                "(q_no <= 32 AND correct IN ('A','B','C','D')) OR (q_no BETWEEN 33 AND 35 AND correct IN ('A','B','C','D','E','F')) "
                "OR (q_no BETWEEN 36 AND 55 AND correct IN ('T','N'))) NOT VALID"))

            # ---------------------------------------------------------------- 4) skan javoblari
            for con in ("ck_scan_answers_value_valid", "ck_scan_answers_q_no_range"):
                await c.execute(text(f"ALTER TABLE scan_answers DROP CONSTRAINT IF EXISTS {con}"))
            if not await _has_col(c, "scan_answers", "question_no"):
                await c.execute(text(f"ALTER TABLE scan_answers ADD COLUMN question_no SMALLINT GENERATED ALWAYS AS ({COMPUTED_Q}) STORED"))
                await c.execute(text(f"ALTER TABLE scan_answers ADD COLUMN part VARCHAR(1) GENERATED ALWAYS AS ({COMPUTED_P}) STORED"))
            await c.execute(text("ALTER TABLE scan_answers ADD CONSTRAINT ck_scan_answers_value_valid CHECK (value IS NULL OR value IN ('A','B','C','D','E','F','T')) NOT VALID"))
            await c.execute(text("ALTER TABLE scan_answers ADD CONSTRAINT ck_scan_answers_q_no_range CHECK (q_no BETWEEN 1 AND 55) NOT VALID"))

            # ---------------------------------------------------------------- 5) natijalar: Rasch ustunlari
            for col in ("rasch_theta", "rasch_se", "rasch_score"):
                if not await _has_col(c, "test_results", col):
                    await c.execute(text(f"ALTER TABLE test_results ADD COLUMN {col} DOUBLE PRECISION"))

            # ---------------------------------------------------------------- 6) Rasch jadvallari (yangi)
            def make_rasch(sync_conn):
                from backend.models import RaschItem, RaschPerson, RaschRun  # noqa: PLC0415
                for model in (RaschRun, RaschItem, RaschPerson):
                    model.__table__.create(sync_conn, checkfirst=True)
            await c.run_sync(make_rasch)

            report["students_total"] = await c.scalar(text("SELECT count(*) FROM students"))
            report["students_with_4digit_id"] = await c.scalar(text("SELECT count(*) FROM students WHERE student_code ~ '^[1-9][0-9]{3}$'"))
            report["duplicate_ids"] = await c.scalar(text("SELECT count(*) FROM (SELECT student_code FROM students GROUP BY 1 HAVING count(*)>1) d"))
            if dry_run:
                await trans.rollback()
                report["mode"] = "dry-run (hech narsa saqlanmadi)"
            else:
                await trans.commit()
                report["mode"] = "bajarildi"
        except Exception:
            await trans.rollback()
            raise
    await engine.dispose()
    return report


if __name__ == "__main__":
    from backend.core.config import get_settings

    rep = asyncio.run(migrate(get_settings().database_url, dry_run="--dry-run" in sys.argv))
    for k, v in rep.items():
        print(f"{k}: {v}")
