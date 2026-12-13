from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import MenuButtonWebApp, WebAppInfo

from backend.core.config import get_settings
from backend.core.logging import setup_logging
from backend.core.tunnel import get_miniapp_url
from bot.handlers import admin, owners, start
from bot.middlewares.db import DbSessionMiddleware

log = logging.getLogger("bot")


async def set_menu_button(bot: Bot) -> None:
    url = None
    for _ in range(10):  # tunnel biroz kechroq ishga tushishi mumkin
        url = await get_miniapp_url(get_settings())
        if url:
            break
        await asyncio.sleep(3)
    if not url:
        log.warning("miniapp_url_unavailable: WEBAPP_URL ni .env ga yozing yoki tunnel loglarini tekshiring")
        return
    await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Ilova", web_app=WebAppInfo(url=url)))
    log.info("menu_button_set", extra={"url": url})


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)

    bot = Bot(settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=RedisStorage.from_url(settings.redis_url))
    dp.update.middleware(DbSessionMiddleware())
    dp.include_router(owners.router)
    dp.include_router(admin.router)
    dp.include_router(start.router)

    asyncio.create_task(set_menu_button(bot))
    await bot.delete_webhook(drop_pending_updates=False)  # polling rejimi: webhook kerak emas
    log.info("bot_started")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
