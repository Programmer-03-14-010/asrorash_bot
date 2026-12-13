"""Javoblarni answer key bilan solishtirish, reyting va statistika. Framework'siz (sof funksiyalar)."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Mapping

from omr.layout import FIELD_COUNT, PART_BLANK, PART_MARK, is_mcq, key_letters_for, letters_for

ANSWERED, BLANK, MULTIPLE, UNCERTAIN = "ANSWERED", "BLANK", "MULTIPLE_MARK", "UNCERTAIN"
VALID_STATUSES = {ANSWERED, BLANK, MULTIPLE, UNCERTAIN}


class GradingError(ValueError):
    pass


@dataclass(frozen=True)
class Grade:
    total: int
    correct: int
    wrong: int
    blank: int
    multiple: int
    uncertain: int
    percent: float
    per_question: tuple[tuple[int, str, str | None, bool | None], ...]  # (maydon, status, value, is_correct|None)
    mcq_correct: int = 0     # 1–35 bo'yicha to'g'ri
    open_correct: int = 0    # 36–45 (a)/(b) bo'yicha to'g'ri qismlar

    @property
    def incorrect_total(self) -> int:
        """Bo'sh va ko'p belgilangan javob NOTO'G'RI hisoblanadi (ball bermaydi): wrong + blank + multiple."""
        return self.wrong + self.blank + self.multiple

    def responses(self) -> dict[int, int | None]:
        """Rasch uchun dixotomik javoblar: to'g'ri=1; xato/bo'sh/ko'p belgilangan=0; noaniq=None (ma'lumot yo'q)."""
        return {q: (None if st == UNCERTAIN else int(ok is True)) for q, st, _v, ok in self.per_question}


def field_is_correct(q: int, status: str, value: str | None, key_value: str) -> bool | None:
    """Bitta maydon to'g'rimi? None = aniqlab bo'lmaydi (noaniq/ko'p belgi yoki bo'sh test javobi ball bermaydi -> False).

    1–35: bo'yalgan harf kalitga teng bo'lsa to'g'ri; bo'sh = noto'g'ri.
    36–45 (a)/(b): kalit 'T' bo'lsa BO'YALGAN bo'lishi, 'N' bo'lsa BO'SH qolgan bo'lishi kerak."""
    if status == UNCERTAIN:
        return None
    if is_mcq(q):
        return status == ANSWERED and value == key_value
    if status == ANSWERED:
        return key_value == PART_MARK
    if status == BLANK:
        return key_value == PART_BLANK
    return False


def grade(answers: Mapping[int, tuple[str, str | None]], key: Mapping[int, str], total: int = FIELD_COUNT) -> Grade:
    """answers/key: maydon raqami (1..55) -> ... ; 36..55 = 36(a),36(b),...,45(a),45(b).

    Har bir maydon faqat BITTA statusga ega bo'lishi shart. UNCERTAIN avtomatik noto'g'ri hisoblanmaydi:
    alohida sanaladi (admin review kutadi). 1–35 da bo'sh javob ball bermaydi (noto'g'ri deb hisoblanadi).
    36–45 (a)/(b): kalit 'T' (bo'yalishi kerak) yoki 'N' (bo'sh qolishi kerak); o'quvchi holati shunga mos bo'lsa to'g'ri.
    """
    if total != FIELD_COUNT:
        raise GradingError("bad_total")   # eski 90 talik format qo'llab-quvvatlanmaydi
    expected = set(range(1, total + 1))
    if set(answers) != expected:
        raise GradingError("answers_incomplete")
    if set(key) != expected:
        raise GradingError("answer_key_incomplete")
    for q, v in key.items():
        if v not in key_letters_for(q):
            raise GradingError(f"bad_key:{q}")

    correct = wrong = blank = multiple = uncertain = mcq_correct = open_correct = 0
    rows = []
    for q in range(1, total + 1):
        status, value = answers[q]
        if status not in VALID_STATUSES:
            raise GradingError(f"bad_status:{q}")
        if not is_mcq(q) and status == BLANK:       # (a)/(b) bo'sh qolishi to'g'ri javob bo'lishi mumkin (kalit 'N')
            if key[q] == PART_BLANK:
                correct += 1
                open_correct += 1
                rows.append((q, status, None, True))
            else:
                blank += 1
                rows.append((q, status, None, False))
            continue
        if status == ANSWERED:
            if value not in letters_for(q):
                raise GradingError(f"bad_value:{q}")
            ok = field_is_correct(q, status, value, key[q])
            correct += ok
            mcq_correct += ok and is_mcq(q)
            open_correct += ok and not is_mcq(q)
            wrong += not ok
            rows.append((q, status, value, ok))
            continue
        blank += status == BLANK
        multiple += status == MULTIPLE
        uncertain += status == UNCERTAIN
        rows.append((q, status, None, None))

    # Invariant: wrong = total - correct - blank - multiple - uncertain (faqat statuslar aniq bo'lganda)
    if wrong != total - correct - blank - multiple - uncertain:
        raise GradingError("counts_inconsistent")
    percent = float((Decimal(correct) * 100 / Decimal(total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return Grade(total, correct, wrong, blank, multiple, uncertain, percent, tuple(rows), mcq_correct, open_correct)


def assign_ranks(scores: Iterable[tuple[int, int]]) -> dict[int, int]:
    """(id, ball) -> {id: o'rin}. Teng ball = teng o'rin ("1224" usuli, competition ranking)."""
    ordered = sorted(scores, key=lambda t: -t[1])
    ranks: dict[int, int] = {}
    prev_score, prev_rank = None, 0
    for idx, (ident, score) in enumerate(ordered, start=1):
        rank = prev_rank if score == prev_score else idx
        ranks[ident] = rank
        prev_score, prev_rank = score, rank
    return ranks


def stats(correct_counts: list[int], total: int) -> dict:
    if not correct_counts:
        return {"participants": 0, "max": None, "min": None, "avg": None, "avg_percent": None}
    avg = sum(correct_counts) / len(correct_counts)
    return {
        "participants": len(correct_counts),
        "max": max(correct_counts),
        "min": min(correct_counts),
        "avg": round(avg, 2),
        "avg_percent": round(avg / total * 100, 2),
    }
