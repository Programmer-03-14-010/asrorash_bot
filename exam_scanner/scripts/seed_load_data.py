"""Yuklama testi uchun ma'lumot: N o'quvchi (4 xonali kodlar 1000+i; N <= 9000), faol test va javob kaliti.
Ishga tushirish (docker): docker compose run --rm api python scripts/seed_load_data.py --users 10000 --test 9999
FAQAT sinov bazasida ishlating!"""
import argparse, asyncio, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select
from backend.core.config import get_settings
from backend.core.db import get_sessionmaker
from backend.models import Student, User
from backend.services import exams as ex


async def main(n: int, code: str) -> None:
    if n > 9000:
        raise SystemExit("4 xonali ID: eng ko'pi bilan 9000 o'quvchi (1000–9999)")
    S = get_sessionmaker()
    admin_id = min(get_settings().admin_ids)
    async with S() as s:
        admin = await s.scalar(select(User).where(User.telegram_id == admin_id))
        if admin is None:
            admin = User(telegram_id=admin_id, full_name="Load Admin", phone=None, language="uz")
            s.add(admin); await s.flush()
        have = await s.scalar(select(Student.id).where(Student.student_code == "1000"))
        if have is None:
            for i in range(n):
                u = User(telegram_id=9_000_000_000 + i, full_name=f"Yuklama Talaba{i}", phone=f"+99890{i:07d}"[:13], language="uz")
                s.add(u); await s.flush()
                s.add(Student(full_name=u.full_name, user_id=u.id, student_code=str(1000 + i)))
                if i % 1000 == 999: await s.flush()
        try:
            exam = await ex.create_exam(s, code=code, name="Load test", created_by=admin.id)
            await ex.save_key(s, exam, {q: ("T" if q > 35 else ("ABCDEF" if q > 32 else "ABCD")[(q * 7 + q // 3) % (6 if q > 32 else 4)]) for q in range(1, 56)}, replace=True)
            await ex.activate(s, exam)
        except ex.ExamError as e:
            print("test:", e.code)
        await s.commit()
    print(f"tayyor: {n} o'quvchi, test {code}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--users", type=int, default=1000); ap.add_argument("--test", default="9999")
    a = ap.parse_args(); asyncio.run(main(a.users, a.test))
