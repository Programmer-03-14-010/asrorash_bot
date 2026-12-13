"""Telegram Mini App initData tekshiruvi va JWT (HS256).

Ataylab faqat standart kutubxona ishlatilgan: bu funksiyalar xavfsizlik uchun
muhim va framework/DB siz alohida test qilinadi.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl

MAX_INIT_DATA_LEN = 4096
CLOCK_SKEW_SECONDS = 300


class InitDataError(Exception):
    """initData yaroqsiz (imzo, muddat yoki format)."""


class TokenError(Exception):
    """JWT yaroqsiz yoki muddati o'tgan."""


@dataclass(frozen=True)
class TelegramUser:
    id: int
    first_name: str
    last_name: str | None
    username: str | None
    language_code: str | None

    @property
    def display_name(self) -> str:
        return " ".join(p for p in (self.first_name, self.last_name) if p).strip()


def verify_init_data(
    init_data: str,
    bot_token: str,
    max_age_seconds: int,
    now: float | None = None,
) -> TelegramUser:
    """Telegram'ning rasmiy HMAC usuli bilan initData ni tekshiradi.

    secret_key = HMAC_SHA256(key="WebAppData", msg=bot_token)
    hash       = HMAC_SHA256(key=secret_key, msg=data_check_string)
    """
    if not isinstance(init_data, str) or not init_data or len(init_data) > MAX_INIT_DATA_LEN:
        raise InitDataError("bad_format")

    pairs = parse_qsl(init_data, keep_blank_values=True)
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise InitDataError("duplicate_keys")
    fields = dict(pairs)

    received_hash = fields.pop("hash", None)
    if not received_hash:
        raise InitDataError("missing_hash")

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), received_hash.encode()):
        raise InitDataError("bad_signature")

    try:
        auth_date = int(fields["auth_date"])
    except (KeyError, ValueError):
        raise InitDataError("bad_auth_date") from None
    current = time.time() if now is None else now
    age = current - auth_date
    if age > max_age_seconds or age < -CLOCK_SKEW_SECONDS:
        raise InitDataError("expired")

    try:
        raw_user = json.loads(fields["user"])
        user_id = int(raw_user["id"])
        first_name = str(raw_user.get("first_name") or "")
    except (KeyError, ValueError, TypeError):
        raise InitDataError("bad_user") from None

    return TelegramUser(
        id=user_id,
        first_name=first_name,
        last_name=raw_user.get("last_name"),
        username=raw_user.get("username"),
        language_code=raw_user.get("language_code"),
    )


# ------------------------------- JWT (HS256) -------------------------------

def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_access_token(secret: str, telegram_id: int, ttl_seconds: int, now: float | None = None) -> str:
    issued = int(time.time() if now is None else now)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": str(telegram_id), "iat": issued, "exp": issued + ttl_seconds}
    signing_input = (
        _b64e(json.dumps(header, separators=(",", ":")).encode())
        + "."
        + _b64e(json.dumps(payload, separators=(",", ":")).encode())
    )
    sig = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return signing_input + "." + _b64e(sig)


def decode_access_token(secret: str, token: str, now: float | None = None) -> int:
    """Token yaroqli bo'lsa telegram_id ni qaytaradi. Rol tokenda SAQLANMAYDI."""
    try:
        head_b64, payload_b64, sig_b64 = token.split(".")
        header = json.loads(_b64d(head_b64))
        if header.get("alg") != "HS256":  # 'none' va boshqa algoritmlarni rad etadi
            raise TokenError("bad_alg")
        signing_input = f"{head_b64}.{payload_b64}"
        expected = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64d(sig_b64)):
            raise TokenError("bad_signature")
        payload = json.loads(_b64d(payload_b64))
        current = time.time() if now is None else now
        if int(payload["exp"]) <= current:
            raise TokenError("expired")
        return int(payload["sub"])
    except TokenError:
        raise
    except Exception:  # noqa: BLE001 - har qanday format xatosi = yaroqsiz token
        raise TokenError("malformed") from None
