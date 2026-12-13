from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import current_user, get_session
from backend.core.config import Settings, get_settings
from backend.core.security import InitDataError, create_access_token, verify_init_data
from backend.models import User
from backend.schemas.auth import AuthOut, ProfileOut, TelegramAuthIn
from backend.services.admins import is_admin, is_owner, sync_admin_name
from backend.services.students import ensure_admin_user

router = APIRouter(prefix="/api", tags=["auth"])


async def build_profile(session: AsyncSession, user: User, settings: Settings) -> ProfileOut:
    return ProfileOut(
        telegram_id=user.telegram_id,
        full_name=user.full_name,
        phone=user.phone,
        student_code=None,     # adminlar o'quvchi emas
        is_admin=True,
        is_owner=is_owner(settings, user.telegram_id),
    )


@router.post("/auth/telegram", response_model=AuthOut)
async def telegram_login(
    body: TelegramAuthIn,
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> AuthOut:
    try:
        tg_user = verify_init_data(body.init_data, settings.bot_token, settings.initdata_max_age_seconds)
    except InitDataError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_init_data") from None

    # Faqat adminlar kira oladi; oddiy foydalanuvchi uchun hech narsa yaratilmaydi.
    if not await is_admin(session, settings, tg_user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin_only")
    user = await ensure_admin_user(session, telegram_id=tg_user.id, full_name=tg_user.display_name or "Admin",
                                   language=tg_user.language_code)
    await sync_admin_name(session, tg_user.id, tg_user.display_name)
    await session.commit()

    token = create_access_token(settings.jwt_secret, user.telegram_id, settings.jwt_ttl_seconds)
    return AuthOut(access_token=token, profile=await build_profile(session, user, settings))


@router.get("/me", response_model=ProfileOut)
async def me(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ProfileOut:
    return await build_profile(session, user, settings)
