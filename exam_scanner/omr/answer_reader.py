"""45 savol / 55 maydon bo'yicha javoblarni o'qish; har bir maydonga BITTA status beriladi.

1–35: A–D (33–35 da A–F) belgilangan doira; 36–45: har bir (a)/(b) qism alohida, bitta doira ('to'g'ri' belgisi).
Bo'sh -> BLANK (ball olmaydi), ikkita doira -> MULTIPLE_MARK (admin tekshiruvi), oraliq -> UNCERTAIN (admin tekshiruvi).
"""
from __future__ import annotations

from dataclasses import dataclass

from omr.bubble_detection import BubbleReader
from omr.config import OmrConfig
from omr.layout import PART_MARK, is_mcq
from omr.template import LETTERS, Template

ANSWERED, BLANK, MULTIPLE, UNCERTAIN = "ANSWERED", "BLANK", "MULTIPLE_MARK", "UNCERTAIN"


@dataclass
class AnswerRead:
    q_no: int
    status: str
    value: str | None
    confidence: float
    fills: dict[str, float]


def decide(fills: list[float], cfg: OmrConfig) -> tuple[str, str | None, float]:
    """Qat'iy qoidalar. Noaniq holat HECH QACHON A/B/C/D deb taxmin qilinmaydi."""
    hi = [i for i, v in enumerate(fills) if v >= cfg.t_mark]
    unclear = [i for i, v in enumerate(fills) if cfg.t_blank < v < cfg.t_mark]
    if not hi and not unclear:
        return BLANK, None, round(1.0 - max(fills), 3)
    if len(hi) >= 2:
        top2 = sorted(fills, reverse=True)[:2]
        return MULTIPLE, None, round(min(top2), 3)
    if len(hi) == 1 and not unclear:
        i = hi[0]
        others = max(v for j, v in enumerate(fills) if j != i)
        return ANSWERED, LETTERS[i], round(max(0.0, min(1.0, fills[i] - others)), 3)
    return UNCERTAIN, None, 0.0


def decide_part(fill: float, cfg: OmrConfig) -> tuple[str, str | None, float]:
    """(a)/(b) qism: bitta doira. Belgilangan = 'T' (to'g'ri), bo'sh = BLANK, oraliq = UNCERTAIN."""
    if fill >= cfg.t_mark:
        return ANSWERED, PART_MARK, round(min(1.0, fill - cfg.t_blank), 3)
    if fill <= cfg.t_blank:
        return BLANK, None, round(1.0 - fill, 3)
    return UNCERTAIN, None, 0.0


def read_answers(reader: BubbleReader, template: Template, cfg: OmrConfig) -> list[AnswerRead]:
    out = []
    for q in sorted(template.answers):
        fills = reader.fills_for_group(template.answers[q])
        if is_mcq(q):
            status, value, conf = decide(fills, cfg)
            out.append(AnswerRead(q, status, value, conf, {L: round(f, 3) for L, f in zip(LETTERS, fills)}))
        else:
            status, value, conf = decide_part(fills[0], cfg)
            out.append(AnswerRead(q, status, value, conf, {PART_MARK: round(fills[0], 3)}))
    return out
