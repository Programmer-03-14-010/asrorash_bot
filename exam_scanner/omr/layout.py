"""Milliy sertifikat (matematika) javob varaqasi tuzilmasi — YAGONA haqiqat manbai.

45 ta raqamlangan savol, 55 ta javob maydoni:
  * 1–35      : test savollari. 1–32 da A/B/C/D; 33–35 da varaqada ALOHIDA A–F oltita doira bor (yangi titul shunday)
  * 36–45     : har bir savolda ikkita ALOHIDA maydon — (a) va (b); har biri bitta doira. O'quvchi o'zi bo'yaydi.
                Kalitda har bir qism uchun to'g'ri holat: 'T' = bo'yalishi kerak, 'N' = bo'sh qolishi kerak.

DB, skaner, API va eksport maydonlarni "field_no" (1..55) bilan ataydi:
  field 1..35  -> savol 1..35 (qism yo'q)
  field 36..55 -> savol 36..45, qism a/b:  36=36(a), 37=36(b), 38=37(a), ... 55=45(b)
"""
from __future__ import annotations

QUESTION_COUNT = 45
MCQ_COUNT = 35                 # 1..35 test savollari
OPEN_FIRST, OPEN_LAST = 36, 45  # 36..45 (a/b)
FIELD_COUNT = 55               # 35 + 10*2
STUDENT_ID_DIGITS = 4
ID_MIN, ID_MAX = 1000, 9999

MCQ_LETTERS = "ABCD"
EXTENDED_LETTERS = "ABCDEF"
PART_MARK = "T"                # (a)/(b) doirasi o'quvchi tomonidan BO'YALGAN
PART_BLANK = "N"               # kalitda: bu qism BO'YALMASDAN qolishi kerak
PARTS = "ab"
EXTENDED_QUESTIONS = (33, 34, 35)   # varaqada A–F (6 ta doira)


def key_letters_for(field_no: int) -> str:
    """KALITDA ruxsat etilgan qiymatlar: 1–32 ABCD, 33–35 ABCDEF, (a)/(b) -> 'T' (bo'yalsin) yoki 'N' (bo'sh qolsin)."""
    return PART_MARK + PART_BLANK if not is_mcq(field_no) else letters_for(field_no)


def letters_for(field_no: int) -> str:
    """O'QILGAN javobda mumkin bo'lgan belgilar: 1–32 ABCD, 33–35 ABCDEF, (a)/(b) -> 'T' (bo'yalgan)."""
    if field_no in EXTENDED_QUESTIONS:
        return EXTENDED_LETTERS
    if is_mcq(field_no):
        return MCQ_LETTERS
    return PART_MARK


def is_mcq(field_no: int) -> bool:
    return 1 <= field_no <= MCQ_COUNT


def field_to_question(field_no: int) -> tuple[int, str]:
    """field_no -> (savol raqami, qism). Test savollarida qism ''."""
    if not 1 <= field_no <= FIELD_COUNT:
        raise ValueError(f"field_no_range:{field_no}")
    if field_no <= MCQ_COUNT:
        return field_no, ""
    i = field_no - OPEN_FIRST
    return OPEN_FIRST + i // 2, PARTS[i % 2]


def question_to_field(question: int, part: str = "") -> int:
    if 1 <= question <= MCQ_COUNT and part == "":
        return question
    if OPEN_FIRST <= question <= OPEN_LAST and part in PARTS:
        return OPEN_FIRST + (question - OPEN_FIRST) * 2 + PARTS.index(part)
    raise ValueError(f"bad_field:{question}{part}")


def field_label(field_no: int) -> str:
    q, p = field_to_question(field_no)
    return f"{q}({p})" if p else str(q)


def parse_label(text: str) -> int:
    """'12' | '36a' | '36(a)' | '36A' -> field_no."""
    t = text.strip().lower().replace("(", "").replace(")", "")
    if t.isdigit():
        return question_to_field(int(t))
    return question_to_field(int(t[:-1]), t[-1])


ALL_FIELDS = tuple(range(1, FIELD_COUNT + 1))
MCQ_FIELDS = tuple(range(1, MCQ_COUNT + 1))
OPEN_FIELDS = tuple(range(MCQ_COUNT + 1, FIELD_COUNT + 1))
