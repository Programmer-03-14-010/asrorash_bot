"""OMR sozlamalari.

DIQQAT: bo'yalish chegaralari (t_blank, t_mark) va sifat chegaralari boshlang'ich qiymatlar.
Ular haqiqiy telefon suratlari bilan kalibrlanishi SHART (omr/calibration/README.md).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

DEFAULT_TEMPLATE = Path(__file__).resolve().parent / "templates" / "titul_v2.json"


@dataclass(frozen=True)
class OmrConfig:
    # --- standart o'lcham (150 dpi A4) ---
    std_w: int = 1241
    std_h: int = 1754

    # --- bo'yalish qarori (0..1 fill ulushi) ---
    t_blank: float = 0.10        # shundan past -> bo'sh
    t_mark: float = 0.60         # shundan yuqori -> aniq bo'yalgan; oraliq -> UNCERTAIN
    ink_threshold: float = 0.55  # normallashgan yorqinlik shundan past -> siyoh
    inner_radius_ratio: float = 0.62
    review_multiple_marks: bool = True

    # --- doira joyini aniqlashtirish ---
    refine_search_px: int = 5
    refine_min_score: float = 0.25

    # --- rasm sifati ---
    min_side_px: int = 900
    min_paper_level: float = 70.0
    max_overexposed_ratio: float = 0.55
    min_sharpness: float = 6.0
    min_template_score: float = 0.10

    # --- ID va ism ---
    student_id_digits: int = 4
    name_match_min: float = 0.6

    def with_overrides(self, **kw) -> "OmrConfig":
        return replace(self, **kw)
