from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from contextlib import asynccontextmanager
from backend.api.routes import admin_students, admins, auth, misc, scans_api, tests_admin
from backend.core.config import get_settings
from backend.core.logging import setup_logging

settings = get_settings()
setup_logging(settings.log_level)
log = logging.getLogger("api")

@asynccontextmanager
async def lifespan(app: FastAPI):
    from arq import create_pool  # noqa: PLC0415
    from arq.connections import RedisSettings  # noqa: PLC0415
    app.state.arq = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    yield
    await app.state.arq.close()


app = FastAPI(
    lifespan=lifespan,
    title=settings.app_name,
    docs_url="/docs" if settings.debug else None,
    redoc_url=None,
    openapi_url="/openapi.json" if settings.debug else None,
)

_MINIAPP_CSP = (
    "default-src 'self'; script-src 'self' https://telegram.org; style-src 'self'; "
    "img-src 'self' data: blob:; connect-src 'self'; "
    "frame-ancestors 'self' https://web.telegram.org https://webk.telegram.org https://webz.telegram.org"
)


_METRICS = {"requests": {}, "scan_uploads": 0}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    key = (request.method, response.status_code // 100)
    _METRICS["requests"][key] = _METRICS["requests"].get(key, 0) + 1
    if request.method == "POST" and request.url.path == "/api/scans" and response.status_code == 202:
        _METRICS["scan_uploads"] += 1
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.url.path.startswith("/app"):
        response.headers["Content-Security-Policy"] = _MINIAPP_CSP
        response.headers["Cache-Control"] = "no-cache"   # Telegram eski JS/CSS ni ushlab qolmasin
    return response


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled_error", extra={"path": request.url.path})
    return JSONResponse({"detail": "internal_error"}, status_code=500)


@app.get("/healthz", include_in_schema=False)
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/metrics", include_in_schema=False)
async def metrics(request: Request):
    """Prometheus formatida oddiy hisoblagichlar. METRICS_TOKEN berilmasa o'chirilgan."""
    from fastapi.responses import PlainTextResponse  # noqa: PLC0415
    if not settings.metrics_token or request.headers.get("x-metrics-token") != settings.metrics_token:
        return JSONResponse({"detail": "not_found"}, status_code=404)
    lines = [f'http_requests_total{{method="{m}",class="{c}xx"}} {n}' for (m, c), n in sorted(_METRICS["requests"].items())]
    lines.append(f"scan_uploads_total {_METRICS['scan_uploads']}")
    return PlainTextResponse("\n".join(lines) + "\n")


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse("/app/")


app.include_router(auth.router)
app.include_router(admin_students.router)
app.include_router(tests_admin.router)
app.include_router(tests_admin.public)
app.include_router(scans_api.router)
app.include_router(scans_api.admin_router)
app.include_router(misc.router)
app.include_router(admins.router)

# 1-3 bosqichlar uchun oddiy Mini App; keyin React (Vite) build bilan almashtiriladi.
app.mount("/app", StaticFiles(directory=Path(__file__).resolve().parents[1] / "static", html=True), name="app")
