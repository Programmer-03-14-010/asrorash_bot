from __future__ import annotations

from collections import Counter

from omr.answer_reader import ANSWERED, AnswerRead


def status_counts(answers: list[AnswerRead]) -> dict[str, int]:
    return dict(Counter(a.status for a in answers))


def min_answer_confidence(answers: list[AnswerRead]) -> float:
    vals = [a.confidence for a in answers if a.status == ANSWERED]
    return min(vals) if vals else 0.0
