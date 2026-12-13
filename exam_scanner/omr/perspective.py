"""Registration markerlarni topish va perspektivani tuzatish."""
from __future__ import annotations

import itertools
from dataclasses import dataclass

import cv2
import numpy as np

from omr.template import Template

MAX_WORK_SIDE = 2000


@dataclass
class Markers:
    points: dict[str, tuple[float, float]]  # TL,TR,BL,BR (asl rasm koordinatalarida)
    side_px: float
    landscape: bool = False


def _background_normalize(gray: np.ndarray) -> np.ndarray:
    h, w = gray.shape
    k = max(15, int(min(h, w) * 0.06)) | 1
    bg = cv2.dilate(gray, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    bg = cv2.GaussianBlur(bg, (0, 0), k / 3)
    return gray.astype(np.float32) / np.maximum(bg.astype(np.float32), 1.0)


def _order(pts: np.ndarray) -> dict[str, int] | None:
    s = pts.sum(axis=1)
    d = pts[:, 0] - pts[:, 1]
    idx = {"TL": int(np.argmin(s)), "BR": int(np.argmax(s)), "TR": int(np.argmax(d)), "BL": int(np.argmin(d))}
    return idx if len(set(idx.values())) == 4 else None


def _candidates(gray: np.ndarray) -> tuple[list[tuple[float, float, float, float]], float]:
    h, w = gray.shape
    scale = min(1.0, MAX_WORK_SIDE / max(h, w))
    small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else gray
    norm = _background_normalize(cv2.GaussianBlur(small, (3, 3), 0))
    bw = (norm < 0.45).astype(np.uint8) * 255
    bw = cv2.morphologyEx(bw, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(bw, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    big = max(small.shape)
    out = []
    for c in contours:
        area = cv2.contourArea(c)
        if area < (0.006 * big) ** 2 or area > (0.08 * big) ** 2:
            continue
        (cx, cy), (rw, rh), _ = cv2.minAreaRect(c)
        if min(rw, rh) < 1 or min(rw, rh) / max(rw, rh) < 0.7:
            continue
        if area / (rw * rh) < 0.78:
            continue
        peri = cv2.arcLength(c, True)
        if len(cv2.approxPolyDP(c, 0.06 * peri, True)) != 4:
            continue
        hull_area = cv2.contourArea(cv2.convexHull(c))
        if hull_area <= 0 or area / hull_area < 0.9:
            continue
        out.append((cx / scale, cy / scale, (rw + rh) / 2 / scale, area / (rw * rh)))
    out.sort(key=lambda t: -(t[2] * t[3]))
    return out[:120], scale


def _inliers(corners: dict[str, np.ndarray], pts_all: np.ndarray, template: Template) -> int:
    """Burchaklardan gomografiya tuzib, nomzodlardan nechtasi shablondagi 28 marker o'rniga tushishini sanaydi."""
    if not template.grid_markers:
        return 0
    names = ["TL", "TR", "BL", "BR"]
    src = np.array([corners[n] for n in names], dtype=np.float32)
    dst = np.array([template.marker_centers[n] for n in names], dtype=np.float32)
    try:
        H = cv2.getPerspectiveTransform(src, dst)
    except cv2.error:
        return 0
    mapped = cv2.perspectiveTransform(pts_all.reshape(-1, 1, 2).astype(np.float32), H).reshape(-1, 2)
    grid = np.array(template.grid_markers)
    tol = 0.012 * template.std_h
    d = np.linalg.norm(mapped[:, None, :] - grid[None, :, :], axis=2).min(axis=1)
    return int((d < tol).sum())


def _outer_corners(cands, pts_all, template: Template) -> Markers | None:
    """4x7 markerli titul: konveks qobiq nuqtalaridan burchak to'rtligini tanlaymiz; to'rtlik shablon
    to'riga eng ko'p nomzodni tushirsa (>= 10 ta) qabul qilinadi. Tasodifiy dog'lar to'riga tushmaydi."""
    if len(cands) < 10 or not template.grid_markers:
        return None
    hull_idx = cv2.convexHull(pts_all.astype(np.float32), returnPoints=False).reshape(-1).tolist()
    hull_idx = sorted(hull_idx, key=lambda i: -(cands[i][2] * cands[i][3]))[:14]
    best, best_n = None, 0
    for combo in itertools.combinations(hull_idx, 4):
        pts = pts_all[list(combo)]
        order = _order(pts)
        if order is None:
            continue
        sizes = [cands[i][2] for i in combo]
        if max(sizes) / max(min(sizes), 1e-6) > 1.6:
            continue
        p = {k: pts[v] for k, v in order.items()}
        top, bot = np.linalg.norm(p["TR"] - p["TL"]), np.linalg.norm(p["BR"] - p["BL"])
        left, right = np.linalg.norm(p["BL"] - p["TL"]), np.linalg.norm(p["BR"] - p["TR"])
        if min(top, bot, left, right) < 1:
            continue
        ratio = ((top + bot) / 2) / ((left + right) / 2)
        exp = template.marker_span_ratio
        portrait_ok = abs(ratio - exp) / exp < 0.25
        landscape_ok = abs(ratio - 1 / exp) / (1 / exp) < 0.25
        if not (portrait_ok or landscape_ok):
            continue
        if landscape_ok and not portrait_ok:
            continue    # yon tomonga burilgan: pipeline rasmni burib qayta chaqiradi (quyida)
        n = _inliers(p, pts_all, template)
        if n > best_n:
            best, best_n = (p, float(np.mean(sizes))), n
    if best is None or best_n < 10:
        return None
    p, side = best
    return Markers({k: (float(v[0]), float(v[1])) for k, v in p.items()}, side, False)


def find_markers(gray: np.ndarray, template: Template) -> Markers | None:
    cands, _ = _candidates(gray)
    if len(cands) < 4:
        return None
    pts_all = np.array([(c[0], c[1]) for c in cands], dtype=np.float64)
    # Yangi titulda 4x7 = 28 ta marker bor: eng tashqi to'rt burchak = TL/TR/BL/BR
    fast = _outer_corners(cands, pts_all, template)
    if fast is not None or template.grid_markers:
        return fast   # 28 markerli titulda tasodifiy to'rtliklarga tayanilmaydi (aks holda soxta moslik chiqadi)
    cands = cands[:14]
    pts_all = pts_all[:14]
    best, best_area = None, 0.0
    for combo in itertools.combinations(range(len(cands)), 4):
        sizes = [cands[i][2] for i in combo]
        if max(sizes) / max(min(sizes), 1e-6) > 1.9:
            continue
        pts = pts_all[list(combo)]
        order = _order(pts)
        if order is None:
            continue
        p = {k: pts[v] for k, v in order.items()}
        top, bot = np.linalg.norm(p["TR"] - p["TL"]), np.linalg.norm(p["BR"] - p["BL"])
        left, right = np.linalg.norm(p["BL"] - p["TL"]), np.linalg.norm(p["BR"] - p["TR"])
        if min(top, bot, left, right) < 1:
            continue
        ratio = ((top + bot) / 2) / ((left + right) / 2)
        exp = template.marker_span_ratio
        portrait_ok = abs(ratio - exp) / exp < 0.30
        landscape_ok = abs(ratio - 1 / exp) / (1 / exp) < 0.30
        if not (portrait_ok or landscape_ok):
            continue
        quad = np.array([p["TL"], p["TR"], p["BR"], p["BL"]])
        area = 0.5 * abs(np.dot(quad[:, 0], np.roll(quad[:, 1], -1)) - np.dot(quad[:, 1], np.roll(quad[:, 0], -1)))
        if area > best_area:
            best_area = area
            best = (p, float(np.mean(sizes)), landscape_ok and not portrait_ok)
    if best is None:
        return None
    p, side, landscape = best
    return Markers({k: (float(v[0]), float(v[1])) for k, v in p.items()}, side, landscape)


def rotated_180(m: Markers) -> Markers:
    """Varaq teskari turgan bo'lsa: burchak nomlarini almashtiramiz (TL<->BR, TR<->BL).
    Markerlar to'rtburchagi sahifa markazida bo'lishi shart emas, shuning uchun rasmni emas, burchaklarni almashtiramiz."""
    p = m.points
    return Markers({"TL": p["BR"], "TR": p["BL"], "BL": p["TR"], "BR": p["TL"]}, m.side_px, m.landscape)


def touches_border(m: Markers, shape: tuple[int, int]) -> bool:
    h, w = shape
    margin = 0.5 * m.side_px
    return any(x < margin or y < margin or x > w - margin or y > h - margin for x, y in m.points.values())


def warp_to_template(img: np.ndarray, m: Markers, template: Template) -> np.ndarray:
    names = ["TL", "TR", "BL", "BR"]
    src = np.array([m.points[n] for n in names], dtype=np.float32)
    dst = np.array([template.marker_centers[n] for n in names], dtype=np.float32)
    H = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(img, H, (template.std_w, template.std_h), flags=cv2.INTER_LINEAR,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=255)
