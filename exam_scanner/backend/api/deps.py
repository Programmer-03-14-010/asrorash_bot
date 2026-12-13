from __future__ import annotations

from typing import AsyncIterator

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings, get_settings
from backend.core.db import get_sessionmaker
from backend.core.security import TokenError, decode_access_token
from backend.models import User
from backend.services.admins import is_admin
from backend.services.students import get_user_by_telegram_id

_bearer = HTTPBearer(auto_error=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> User:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not_authenticated")
    try:
        telegram_id = decode_access_token(settings.jwt_secret, creds.credentials)
    except TokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_token") from None
    # Tizim FAQAT adminlar uchun: rol HAR SAFAR serverda (.env + bot_admins) tekshiriladi
    # (admin ro'yxatdan chiqarilsa, eski token ham darhol ishlamay qoladi).
    if not await is_admin(session, settings, telegram_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin_only")
    user = await get_user_by_telegram_id(session, telegram_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "unknown_user")
    return user


async def require_admin(
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> User:
    # Rol HAR SAFAR serverda tekshiriladi; token yoki frontend roliga ishonilmaydi.
    if not await is_admin(session, settings, user.telegram_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin_only")
    return user
