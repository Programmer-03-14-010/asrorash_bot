"""Bazani ISHGA TUSHIRISHGA tayyorlaydi — bitta buyruq, hamma holatda xavfsiz (idempotent):
  * baza bo'sh bo'lsa  -> barcha jadvallar yaratiladi (yangi o'rnatish);
  * eski (90 savol / 6 xonali ID) baza bo'lsa -> ma'lumotlar saqlangan holda yangi formatga o'tkaziladi;
  * allaqachon yangi bo'lsa -> hech narsa o'zgarmaydi.
docker-compose ichidagi `migrate` xizmati shuni ishga tushiradi, qo'lda hech narsa qilish shart emas.
"""
from __future__ import annotations

import asyncio
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from database.migrate_to_v2 import migrate


async def _create_new_tables(url: str) -> None:
    """Keyingi yangilanishlarda qo'shilgan jadvallar (mavjud bo'lsa tegilmaydi)."""
    from backend.models import BotAdmin  # noqa: PLC0415
    engine = create_async_engine(url)
    try:
        async with engine.begin() as c:
            await c.run_sync(BotAdmin.__table__.create, checkfirst=True)
    finally:
        await engine.dispose()


async def init(url: str) -> str:
    engine = create_async_engine(url)
    try:
        for attempt in range(30):          # baza endigina ko'tarilayotgan bo'lishi mumkin
            try:
                async with engine.connect() as c:
                    has = await c.scalar(text("SELECT to_regclass('public.students') IS NOT NULL"))
                break
            except Exception:  # noqa: BLE001
                if attempt == 29:
                    raise
                await asyncio.sleep(2)
        if not has:
            from backend.models import Base  # noqa: PLC0415
            async with engine.begin() as c:
                await c.run_sync(Base.metadata.create_all)
            return "yangi baza yaratildi"
    finally:
        await engine.dispose()
    rep = await migrate(url)
    await _create_new_tables(url)
    return f"mavjud baza tekshirildi/yangilandi: {rep}"


if __name__ == "__main__":
    from backend.core.config import get_settings

    print(asyncio.run(init(get_settings().database_url)))
    sys.exit(0)
