"""Mini App uchun ommaviy URL ni aniqlash.

Tartib: 1) WEBAPP_URL (doimiy domen), 2) Cloudflare quick tunnel /quicktunnel.
"""
from __future__ import annotations

import asyncio
import json
import urllib.request

from backend.core.config import Settings


def _resolve_sync(settings: Settings) -> str | None:
    if settings.webapp_url:
        return settings.webapp_url.rstrip("/")
    try:
        url = settings.tunnel_metrics_url.rstrip("/") + "/quicktunnel"
        with urllib.request.urlopen(url, timeout=3) as resp:  # noqa: S310 - ichki servis
            host = json.load(resp).get("hostname")
        return f"https://{host}" if host else None
    except Exception:  # noqa: BLE001
        return None


async def get_webapp_base_url(settings: Settings) -> str | None:
    return await asyncio.to_thread(_resolve_sync, settings)


async def get_miniapp_url(settings: Settings) -> str | None:
    base = await get_webapp_base_url(settings)
    return f"{base}/app/" if base else None
