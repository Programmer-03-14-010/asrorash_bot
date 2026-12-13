"""Milliy sertifikat darajalari (umumta'lim fanlari): Rasch T-balli -> daraja.

Chegaralar (uzbmb.uz): 70+ A+, 65–69,9 A, 60–64,9 B+, 55–59,9 B, 50–54,9 C+, 46–49,9 C, 46 dan past — sertifikat yo'q.
Chegaralar o'zgarsa, faqat shu faylni tahrirlang.
"""
from __future__ import annotations

LEVELS: tuple[tuple[float, str], ...] = ((70.0, "A+"), (65.0, "A"), (60.0, "B+"), (55.0, "B"), (50.0, "C+"), (46.0, "C"))
NO_LEVEL = "Berilmaydi"      # ball 46 dan past
NOT_COMPUTED = "—"           # Rasch balli hali hisoblanmagan
FEW_PERSONS = 30             # bundan kam qatnashchida daraja taxminiy


MAX_SCORE = 75.0             # milliy sertifikat shkalasi: 0–75 ball


def display_score(rasch_score: float | None, correct: int, total: int, participants: int) -> tuple[float | None, bool]:
    """(ball, taxminiy_mi). Rasch T-ball guruhga NISBIY: u faqat yetarli qatnashchi (>= FEW_PERSONS) bo'lganda ishonchli.
    Kam qatnashchida ball to'g'ri javoblar ulushidan (0–75 shkala) olinadi va TAXMINIY deb belgilanadi — daraja har doim chiqadi.
    Rasmiy imtihonning aniq o'tkazish formulasi ochiq e'lon qilinmagan, shuning uchun u bilan 100% mos kelishi kafolatlanmaydi;
    chegaralar (C 46 ... A+ 70) rasmiy."""
    if rasch_score is not None and rasch_score == rasch_score and participants >= FEW_PERSONS:
        return round(float(rasch_score), 1), False
    if not total:
        return None, True
    return round(MAX_SCORE * correct / total, 1), True


def level_for(score: float | None) -> str:
    """Daraja ekranda ko'rinadigan (bir xonali kasrli) ball bo'yicha aniqlanadi: ball va daraja hech qachon zid bo'lmaydi."""
    if score is None or score != score:      # None yoki NaN
        return NOT_COMPUTED
    shown = round(float(score), 1)
    return next((name for low, name in LEVELS if shown >= low), NO_LEVEL)
