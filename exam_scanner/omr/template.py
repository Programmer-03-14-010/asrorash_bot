"""Titul shabloni (koordinatalar JSON dan). Doira joylashuvi HECH QACHON rasmdan taxmin qilinmaydi."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from omr.config import DEFAULT_TEMPLATE, OmrConfig

from omr.layout import FIELD_COUNT, QUESTION_COUNT

LETTERS = "ABCDEF"   # 33–35 da A–F; qolganida faqat dastlabki 4 tasi (doira soniga qarab)


@dataclass(frozen=True)
class Template:
    version: str
    std_w: int
    std_h: int
    marker_centers: dict[str, tuple[float, float]]   # standart piksel koordinatalarida (TL,TR,BL,BR)
    marker_span_ratio: float                          # kenglik/balandlik (markerlar markazlari orasida)
    radius_px: float
    answers: dict[int, list[tuple[float, float]]]     # maydon(field_no 1..55) -> doira markazlari (x,y piksel)
    student_id: list[list[tuple[float, float]]]       # ustun (4 ta) -> [0..9] raqam markazlari
    name_box: tuple[int, int, int, int] | None = None  # yangi titulda ism qutisi yo'q -> None
    grid_markers: tuple[tuple[float, float], ...] = ()  # barcha 28 marker markazi (standart piksel)

    @property
    def question_count(self) -> int:
        return QUESTION_COUNT

    @property
    def field_count(self) -> int:
        return len(self.answers)


def load_template(path: Path | str = DEFAULT_TEMPLATE, cfg: OmrConfig | None = None) -> Template:
    cfg = cfg or OmrConfig()
    d = json.loads(Path(path).read_text())
    pw, ph = d["page_pt"]
    sx, sy = cfg.std_w / pw, cfg.std_h / ph

    def px(pt):  # PDF (pastdan) -> piksel (yuqoridan)
        return (pt[0] * sx, (ph - pt[1]) * sy)

    centers = {}
    for name, (x, top, size) in d["markers"].items():
        centers[name] = ((x + size / 2) * sx, (top + size / 2) * sy)
    w = ((centers["TR"][0] - centers["TL"][0]) + (centers["BR"][0] - centers["BL"][0])) / 2
    h = ((centers["BL"][1] - centers["TL"][1]) + (centers["BR"][1] - centers["TR"][1])) / 2
    nb = d.get("name_box")
    if len(d["answers"]) != FIELD_COUNT or len(d["student_id"]) != cfg.student_id_digits:
        raise ValueError("template_layout_mismatch")
    return Template(
        version=d["version"],
        std_w=cfg.std_w,
        std_h=cfg.std_h,
        marker_centers=centers,
        marker_span_ratio=w / h,
        radius_px=d["bubble_radius"] * (sx + sy) / 2,
        answers={int(q): [px(p) for p in row] for q, row in d["answers"].items()},
        student_id=[[px(p) for p in col] for col in d["student_id"]],
        grid_markers=tuple(px(p) for p in d.get("grid_markers", [])),
        name_box=(int(nb[0] * sx), int(nb[1] * sy), int(nb[2] * sx), int(nb[3] * sy)) if nb else None,
    )
