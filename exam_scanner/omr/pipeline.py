"""To'liq OMR pipeline: rasm -> sifat -> markerlar -> perspektiva -> normallash -> doiralar -> ID -> OCR."""
from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np

from omr import image_quality, ocr, perspective
from omr.answer_reader import MULTIPLE, UNCERTAIN, AnswerRead, read_answers
from omr.bubble_detection import BubbleReader, normalize
from omr.confidence import min_answer_confidence, status_counts
from omr.config import OmrConfig
from omr.id_reader import IdRead, read_grid
from omr.template import Template, load_template

AUTO_OK, NEEDS_REVIEW, INVALID_IMAGE = "AUTO_OK", "NEEDS_REVIEW", "INVALID_IMAGE"


@dataclass
class ScanOutcome:
    status: str
    reasons: list[str] = field(default_factory=list)       # INVALID_IMAGE / review sabablari
    flags: list[str] = field(default_factory=list)         # ogohlantirishlar (review talab qilmaydi)
    quality: dict = field(default_factory=dict)
    template_version: str = ""
    student_id: IdRead | None = None
    answers: list[AnswerRead] = field(default_factory=list)
    name_text: str | None = None
    name_state: str = ""
    warped_gray: np.ndarray | None = None
    counts: dict[str, int] = field(default_factory=dict)
    min_confidence: float = 0.0


def _invalid(reasons: list[str], quality: dict, version: str, warped=None) -> ScanOutcome:
    return ScanOutcome(INVALID_IMAGE, reasons=reasons, quality=quality, template_version=version, warped_gray=warped)


def scan_image(
    img: np.ndarray,
    template: Template | None = None,
    cfg: OmrConfig | None = None,
    run_ocr: bool = True,
) -> ScanOutcome:
    cfg = cfg or OmrConfig()
    template = template or load_template(cfg=cfg)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img

    quality, problems = image_quality.raw_checks(gray, cfg)
    if problems:
        return _invalid(problems, quality, template.version)

    markers = perspective.find_markers(gray, template)
    if markers is None or markers.landscape:
        # Telefon yon tomonga burilgan bo'lishi mumkin: 90° va 270° urinib ko'ramiz
        for code in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE):
            rot = cv2.rotate(gray, code)
            m2 = perspective.find_markers(rot, template)
            if m2 is not None and not m2.landscape:
                gray, markers = rot, m2
                break
    if markers is None or markers.landscape:
        return _invalid(["markers_not_found"], quality, template.version)
    if perspective.touches_border(markers, gray.shape):
        return _invalid(["cropped"], quality, template.version)

    warped = perspective.warp_to_template(gray, markers, template)
    q2, problems = image_quality.sheet_checks(warped, cfg)
    quality.update(q2)

    # Varaq teskari (180°) bo'lishi mumkin: markerlar bir xil, shuning uchun halqa kontrasti bo'yicha tanlaymiz
    best_score, best_img, best_rot = -1.0, warped, 0
    for rot, cand in ((0, warped),
                      (180, perspective.warp_to_template(gray, perspective.rotated_180(markers), template))):
        score = BubbleReader(normalize(cand), template, cfg).template_score()
        if score > best_score:
            best_score, best_img, best_rot = score, cand, rot
    quality["template_score"] = round(best_score, 3)
    quality["rotation"] = best_rot
    warped = best_img
    if best_score < cfg.min_template_score:
        problems.append("template_mismatch")
    if problems:
        return _invalid(problems, quality, template.version, warped)

    reader = BubbleReader(normalize(warped), template, cfg)
    answers = read_answers(reader, template, cfg)
    sid = read_grid(reader, template.student_id, cfg)
    counts = status_counts(answers)

    reasons: list[str] = []
    flags: list[str] = []
    if not sid.complete:
        reasons.append("student_id_unreadable")
    if counts.get(UNCERTAIN, 0):
        reasons.append(f"uncertain_answers:{counts[UNCERTAIN]}")
    if counts.get(MULTIPLE, 0):
        (reasons if cfg.review_multiple_marks else flags).append(f"multiple_marks:{counts[MULTIPLE]}")
    if counts.get(UNCERTAIN, 0) > template.field_count * 0.3:
        reasons.append("poor_image_suspected")

    name_text, name_state = (None, "skipped")
    if run_ocr and template.name_box is not None:   # yangi titulda ism qutisi yo'q -> OCR o'tkazib yuboriladi
        name_text, name_state = ocr.read_name(warped, template)
        if name_state == "unavailable":
            flags.append("ocr_unavailable")
        elif name_state in ("blank", "unreadable"):
            flags.append("name_" + name_state)

    return ScanOutcome(
        status=NEEDS_REVIEW if reasons else AUTO_OK,
        reasons=reasons,
        flags=flags,
        quality=quality,
        template_version=template.version,
        student_id=sid,
        answers=answers,
        name_text=name_text,
        name_state=name_state,
        warped_gray=warped,
        counts=counts,
        min_confidence=min_answer_confidence(answers),
    )
