"""Doira ichidagi bo'yalish darajasini piksel intensivligi bo'yicha o'lchash (OpenCV)."""
from __future__ import annotations

import cv2
import numpy as np

from omr.config import OmrConfig
from omr.template import Template


def normalize(gray: np.ndarray) -> np.ndarray:
    """Yorug'likni tekislash: qog'oz ~1.0, siyoh ~0..0.4. float32 [0,1]."""
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (35, 35))
    bg = cv2.GaussianBlur(cv2.dilate(gray, k), (0, 0), 15)
    norm = gray.astype(np.float32) / np.maximum(bg.astype(np.float32), 1.0)
    return np.clip(cv2.GaussianBlur(norm, (0, 0), 0.8), 0.0, 1.0)


def _disc_mask(r: float) -> np.ndarray:
    ri = int(np.ceil(r))
    yy, xx = np.mgrid[-ri: ri + 1, -ri: ri + 1]
    return (xx * xx + yy * yy) <= r * r


def _ring_template(radius: float) -> np.ndarray:
    th = int(radius) + 3
    t = np.zeros((2 * th + 1, 2 * th + 1), np.float32)
    cv2.circle(t, (th, th), int(round(radius)), 1.0, thickness=2, lineType=cv2.LINE_AA)
    return t


class BubbleReader:
    def __init__(self, norm: np.ndarray, template: Template, cfg: OmrConfig):
        self.norm, self.t, self.cfg = norm, template, cfg
        self.inv = 1.0 - norm
        self.r_in = cfg.inner_radius_ratio * template.radius_px
        self.mask = _disc_mask(self.r_in)
        self.ring = _ring_template(template.radius_px)
        self.th = self.ring.shape[0] // 2
        self.baseline = self._empty_baseline()

    def _mean_norm(self, cx: float, cy: float) -> float | None:
        ri = int(np.ceil(self.r_in))
        x, y = int(round(cx)), int(round(cy))
        h, w = self.norm.shape
        if x - ri < 0 or y - ri < 0 or x + ri + 1 > w or y + ri + 1 > h:
            return None
        return float(self.norm[y - ri: y + ri + 1, x - ri: x + ri + 1][self.mask].mean())

    def _empty_baseline(self) -> float:
        """Bo'sh doiraning 'qoraligi' (harf, qog'oz yorqinligi). Median: ko'pchilik doira bo'sh."""
        vals = [self._mean_norm(cx, cy) for row in self.t.answers.values() for cx, cy in row]
        vals = [1.0 - v for v in vals if v is not None]
        return float(np.median(vals)) if vals else 0.0

    def _shift(self, cx: float, cy: float) -> tuple[int, int, float] | None:
        s, th = self.cfg.refine_search_px, self.th
        half = th + s
        x, y = int(round(cx)), int(round(cy))
        h, w = self.inv.shape
        if x - half < 0 or y - half < 0 or x + half + 1 > w or y + half + 1 > h:
            return None
        crop = self.inv[y - half: y + half + 1, x - half: x + half + 1]
        res = cv2.matchTemplate(crop, self.ring, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        return loc[0] - s, loc[1] - s, float(score)

    def group_shift(self, centers: list[tuple[float, float]]) -> tuple[int, int]:
        """Bir satr/ustundagi doiralar siljishining medianasi (bitta noto'g'ri doira ta'sir qilmasin)."""
        shifts = [self._shift(cx, cy) for cx, cy in centers]
        ok = [(dx, dy) for s in shifts if s and s[2] >= self.cfg.refine_min_score for dx, dy, _ in [s]]
        if len(ok) < max(2, len(centers) // 2):
            return 0, 0
        return int(np.median([a for a, _ in ok])), int(np.median([b for _, b in ok]))

    def fill(self, cx: float, cy: float) -> float:
        ri = int(np.ceil(self.r_in))
        x, y = int(round(cx)), int(round(cy))
        h, w = self.norm.shape
        if x - ri < 0 or y - ri < 0 or x + ri + 1 > w or y + ri + 1 > h:
            return 0.0
        vals = self.norm[y - ri: y + ri + 1, x - ri: x + ri + 1][self.mask]
        dark = float((vals < self.cfg.ink_threshold).mean())
        soft = float(np.clip((1.0 - vals.mean() - self.baseline) / 0.70, 0.0, 1.0))
        return max(dark, soft)

    def fills_for_group(self, centers: list[tuple[float, float]]) -> list[float]:
        dx, dy = self.group_shift(centers)
        return [self.fill(cx + dx, cy + dy) for cx, cy in centers]

    def template_score(self) -> float:
        """Shablon tanilganini tekshiradi: halqa (ring) kontrasti. Noto'g'ri yo'nalish/varaqda ~0."""
        r = self.t.radius_px
        ri = int(np.ceil(r * 1.9)) + 1
        yy, xx = np.mgrid[-ri: ri + 1, -ri: ri + 1]
        d = np.sqrt(xx * xx + yy * yy)
        ring_m, out_m = (d >= r - 1.2) & (d <= r + 1.2), (d >= r * 1.45) & (d <= r * 1.85)
        diffs = []
        pts = [self.t.answers[q][k] for q in range(1, 36, 3) for k in range(4)]
        pts += self.t.student_id[0]
        h, w = self.inv.shape
        for cx, cy in pts:
            dx, dy = 0, 0
            s = self._shift(cx, cy)
            if s and s[2] >= self.cfg.refine_min_score:
                dx, dy = s[0], s[1]
            x, y = int(round(cx + dx)), int(round(cy + dy))
            if x - ri < 0 or y - ri < 0 or x + ri + 1 > w or y + ri + 1 > h:
                continue
            patch = self.inv[y - ri: y + ri + 1, x - ri: x + ri + 1]
            diffs.append(float(patch[ring_m].mean() - patch[out_m].mean()))
        return float(np.median(diffs)) if diffs else 0.0
