"""Ism, telefon va o'quvchi ID (4 xonali) validatsiyasi. Framework'siz."""
from __future__ import annotations

import re
import secrets

_APOSTROPHES = {"ʻ": "'", "ʼ": "'", "’": "'", "‘": "'", "`": "'", "´": "'"}
_NAME_TOKEN = re.compile(r"[^\W\d_]+(?:['\-][^\W\d_]+)*")
_PHONE_STRIP = re.compile(r"[\s\-().]")
_DIGITS = re.compile(r"[0-9]+")
_STUDENT_CODE = re.compile(r"[1-9][0-9]{3}")   # 1000–9999


def normalize_full_name(raw: str) -> str:
    """Ism-familiyani tozalaydi. Kamida 2 ta so'z (ism va familiya) kerak.

    Apostrof variantlari (ʻ ʼ ’ ‘ ` ´) bitta ' ga keltiriladi.
    """
    text = " ".join(raw.split())
    for src, dst in _APOSTROPHES.items():
        text = text.replace(src, dst)
    if not 3 <= len(text) <= 100:
        raise ValueError("name_length")
    parts = text.split(" ")
    if not 2 <= len(parts) <= 5:
        raise ValueError("name_parts")
    for part in parts:
        if len(part) < 2 or not _NAME_TOKEN.fullmatch(part):
            raise ValueError("name_chars")
    return " ".join(p[:1].upper() + p[1:] for p in parts)


def normalize_phone(raw: str) -> str:
    """Telefonni +XXXXXXXXXXXX ko'rinishiga keltiradi yoki ValueError beradi.

    O'zbekiston: +998 XX XXX XX XX (9 xonali mahalliy raqam ham qabul qilinadi).
    Boshqa davlatlar: faqat '+' bilan, 8-15 xona.
    """
    s = _PHONE_STRIP.sub("", raw.strip())
    if not s:
        raise ValueError("phone_empty")
    has_plus = s.startswith("+")
    digits = s[1:] if has_plus else s
    if not _DIGITS.fullmatch(digits):
        raise ValueError("phone_chars")

    if not has_plus:
        if len(digits) == 9:
            digits = "998" + digits
        elif len(digits) == 12 and digits.startswith("998"):
            pass
        else:
            raise ValueError("phone_format")

    if digits.startswith("998"):
        if len(digits) != 12 or digits[3] in "01":
            raise ValueError("phone_format")
    elif not 8 <= len(digits) <= 15 or digits[0] == "0":
        raise ValueError("phone_format")
    return "+" + digits


def is_valid_student_code(value: str) -> bool:
    """4 xonali ID: 1000–9999 (birinchi raqam 0 emas)."""
    return isinstance(value, str) and _STUDENT_CODE.fullmatch(value) is not None


def generate_student_code() -> str:
    """Tasodifiy 4 xonali kod (1000–9999). Takrorlanmasligi DB UNIQUE va services.students.allocate_code da ta'minlanadi."""
    return str(secrets.randbelow(9000) + 1000)
