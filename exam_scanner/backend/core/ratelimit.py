"""Redis asosidagi oddiy rate limiting (fixed window). Redis ishlamasa so'rov o'tkaziladi (fail-open) va log yoziladi."""
from __future__ import annotations

import logging
from functools import lru_cache

from fastapi import Depends, HTTPException, Request, status
from redis.asyncio import Redis

from backend.core.config import Settings, get_settings

log = logging.getLogger("ratelimit")


@lru_cache
def get_redis(url: str) -> Redis:
    return Redis.from_url(url, decode_responses=True)


def rate_limit(scope: str, limit: int, window_seconds: int):
    async def dep(request: Request, settings: Settings = Depends(get_settings)) -> None:
        ident = request.client.host if request.client else "unknown"
        fwd = request.headers.get("cf-connecting-ip")  # Cloudflare tunnel orqali haqiqiy IP
        ident = fwd or ident
        key = f"rl:{scope}:{ident}"
        try:
            r = get_redis(settings.redis_url)
            n = await r.incr(key)
            if n == 1:
                await r.expire(key, window_seconds)
            if n > limit:
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "rate_limited")
        except HTTPException:
            raise
        except Exception:  # noqa: BLE001
            log.warning("ratelimit_backend_error")
    return dep
