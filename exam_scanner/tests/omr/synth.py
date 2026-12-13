"""Sintetik titul suratlari generatori (OMR regressiya testlari uchun).

DIQQAT: sintetik suratlar faqat regressiya va xavfsizlik tekshiruvi uchun. Haqiqiy telefon suratlaridagi
aniqlik bilan almashtirib bo'lmaydi.
"""
from __future__ import annotations

import functools
import random
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from omr import layout
from omr.template import LETTERS, Template, load_template

ROOT = Path(__file__).resolve().parents[2]
PDF = ROOT / "omr" / "templates" / "titul_v2.pdf"
INK = (115, 50, 20)  # BGR, to'q ko'k ruchka


@functools.lru_cache(maxsize=1)
def base_sheet() -> np.ndarray:
    d = tempfile.mkdtemp()
    subprocess.run(["pdftoppm", "-r", "150", "-png", "-singlefile", str(PDF), f"{d}/b"], check=True)
    img = cv2.imread(f"{d}/b.png")
    assert img.shape[:2] == (1754, 1241), img.shape
    return img


@functools.lru_cache(maxsize=1)
def tpl() -> Template:
    return load_template()


def draw_mark(img, c, style="full", rng=None):
    rng = rng or random.Random(0)
    r = tpl().radius_px
    cx, cy = int(round(c[0] + rng.uniform(-1.5, 1.5))), int(round(c[1] + rng.uniform(-1.5, 1.5)))
    layer = img.copy()
    if style in ("full", "light", "smudge"):
        cv2.ellipse(layer, (cx, cy), (int(r * rng.uniform(0.85, 1.0)), int(r * rng.uniform(0.85, 1.0))),
                    rng.uniform(0, 180), 0, 360, INK, -1, cv2.LINE_AA)
        alpha = {"full": rng.uniform(0.9, 1.0), "light": 0.22, "smudge": 0.30}[style]
    elif style == "partial":
        cv2.ellipse(layer, (cx, cy), (int(r), int(r)), 0, 0, 360, INK, -1, cv2.LINE_AA)
        cv2.rectangle(layer, (cx - int(r) - 2, cy - int(r) - 2), (cx + int(r) + 2, cy - 1), (255, 255, 255), -1)
        alpha = 1.0  # taxminan yarmi bo'yalgan
    elif style == "dot":
        cv2.circle(layer, (cx, cy), 3, INK, -1, cv2.LINE_AA)
        alpha = 1.0
    else:
        raise ValueError(style)
    cv2.addWeighted(layer, alpha, img, 1 - alpha, 0, img)


def make_sheet(answers: dict[int, str | list[str] | tuple], student_id="1234",
               seed=0, student_cols_skip=(), special: dict | None = None) -> np.ndarray:
    """answers: maydon(1..55) -> 'A' | ['A','C'] (ikkita) | 'T' ((a)/(b) belgilangan) | None (bo'sh).
    special: {(field,'B'): 'light'|'partial'|...}  ((a)/(b) uchun harf o'rniga 'T')."""
    rng = random.Random(seed)
    img = base_sheet().copy()
    t = tpl()

    def centre(f, L):
        return t.answers[f][0] if L == layout.PART_MARK else t.answers[f][LETTERS.index(L)]
    for f, v in answers.items():
        if v is None:
            continue
        for L in ([v] if isinstance(v, str) else v):
            draw_mark(img, centre(f, L), "full", rng)
    for (f, L), style in (special or {}).items():
        draw_mark(img, centre(f, L), style, rng)
    for col, ch in enumerate(student_id):
        if col not in student_cols_skip and ch != "?":
            draw_mark(img, t.student_id[col][int(ch)], "full", rng)
    return img


def camera(img: np.ndarray, seed=0, angle=0.0, persp=0.04, blur=0.0, light=0.25, noise=2.0,
           jpeg=70, canvas=(2200, 1700), scale=0.84, rot90=0, gain=1.0) -> np.ndarray:
    """Telefon kamerasi simulyatsiyasi: perspektiva, burilish, notekis yorug'lik, xiralik, shovqin, JPEG."""
    rng = np.random.default_rng(seed)
    H, W = canvas
    h, w = img.shape[:2]
    s = min(H * scale / h, W * scale / w)
    sw, sh = w * s, h * s
    cx, cy = W / 2 + rng.uniform(-20, 20), H / 2 + rng.uniform(-20, 20)
    quad = np.array([[-sw / 2, -sh / 2], [sw / 2, -sh / 2], [sw / 2, sh / 2], [-sw / 2, sh / 2]])
    a = np.deg2rad(angle)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    quad = quad @ R.T + [cx, cy]
    quad += rng.uniform(-persp, persp, quad.shape) * [sw, sh]
    src = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    M = cv2.getPerspectiveTransform(src, quad.astype(np.float32))
    bg = np.full((H, W, 3), (55, 85, 125), np.uint8)
    out = cv2.warpPerspective(img, M, (W, H), dst=bg, borderMode=cv2.BORDER_TRANSPARENT)
    gx = np.linspace(1 - light, 1 + light * 0.4, W)[None, :, None]
    gy = np.linspace(1 + light * 0.2, 1 - light * 0.5, H)[:, None, None]
    out = np.clip(out.astype(np.float32) * gx * gy * gain, 0, 255)
    if blur > 0:
        out = cv2.GaussianBlur(out, (0, 0), blur)
    out = np.clip(out + rng.normal(0, noise, out.shape), 0, 255).astype(np.uint8)
    ok, enc = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, jpeg])
    out = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    for _ in range(rot90 % 4):
        out = cv2.rotate(out, cv2.ROTATE_90_CLOCKWISE)
    return out


def cycle_answers() -> dict[int, str | None]:
    """1–35: davriy harflar (33–35 da A–F ham ishlatiladi); (a)/(b) maydonlar: juft maydon belgilangan, toq maydon bo'sh."""
    out: dict[int, str | None] = {}
    for f in layout.ALL_FIELDS:
        if layout.is_mcq(f):
            L = layout.letters_for(f)
            out[f] = L[(f * 7 + f // 3) % len(L)]
        else:
            out[f] = layout.PART_MARK if f % 2 == 0 else None
    return out


def key_for(truth: dict[int, str | None]) -> dict[int, str]:
    """Kalit: 1–35 — haqiqiy harf; (a)/(b) — 'T' (bo'yalishi kerak) yoki 'N' (bo'sh qolishi kerak)."""
    return {f: (v if layout.is_mcq(f) else (layout.PART_MARK if v == layout.PART_MARK else layout.PART_BLANK)) for f, v in truth.items()}
