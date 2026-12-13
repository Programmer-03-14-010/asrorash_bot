"""Rasm sifatini tekshirish (xiralik, yorug'lik, ruxsat, kesilish)."""
from __future__ import annotations

import cv2
import numpy as np

from omr.config import OmrConfig


def raw_checks(gray: np.ndarray, cfg: OmrConfig) -> tuple[dict, list[str]]:
    h, w = gray.shape
    problems: list[str] = []
    if min(h, w) < cfg.min_side_px:
        problems.append("low_resolution")
    return {"width": int(w), "height": int(h)}, problems


def sheet_checks(warped_gray: np.ndarray, cfg: OmrConfig) -> tuple[dict, list[str]]:
    """Perspektiva tuzatilgan titul bo'yicha sifat ko'rsatkichlari."""
    h, w = warped_gray.shape
    body = warped_gray[int(h * 0.20): int(h * 0.95), int(w * 0.05): int(w * 0.95)]
    paper_level = float(np.percentile(body, 80))
    overexposed = float((body >= 253).mean())
    sharp = float(cv2.Laplacian(body, cv2.CV_64F).var())
    metrics = {
        "paper_level": round(paper_level, 1),
        "overexposed_ratio": round(overexposed, 3),
        "sharpness": round(sharp, 2),
    }
    problems: list[str] = []
    if paper_level < cfg.min_paper_level:
        problems.append("too_dark")
    if sharp < cfg.min_sharpness:
        problems.append("blurry")
    return metrics, problems
