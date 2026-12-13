"""Yangi titul (assets/titul/titul_v2_source.png — foydalanuvchi taqdim etgan rasm) dan:
   1) omr/templates/titul_v2.json  (marker va doira koordinatalari — rasmdan O'LCHANGAN, taxmin emas)
   2) omr/templates/titul_v2.pdf   (A4; asl rasm piksellari o'zgarishsiz joylashtiriladi)

Rasm pastdan kesilgan: 1–35 blokida 15-savol qatori yo'q edi. U 14-qatorning ASL piksellaridan nusxa
(ketma-ket qator qadami bilan) qilib qo'shiladi; "15" yozuvi 14 va 5 raqamlarining asl belgilaridan yig'iladi.

Ishga tushirish:  python tools/build_titul_v2.py
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "assets" / "titul" / "titul_v2_source.png"
COMPOSED = ROOT / "assets" / "titul" / "titul_v2_composed.png"
OUT_JSON = ROOT / "omr" / "templates" / "titul_v2.json"
OUT_PDF = ROOT / "omr" / "templates" / "titul_v2.pdf"

PAGE_W, PAGE_H = A4            # 595.28 x 841.89 pt
CONTENT_W_PT = 540.0           # rasm kengligi sahifada (chetlardan ~27.6 pt)
EXTRA_BOTTOM = 48              # 15-qator uchun pastga qo'shiladigan oq maydon (px)


def detect(img):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, b = cv2.threshold(g, 128, 255, cv2.THRESH_BINARY_INV)
    n, lab, st, cen = cv2.connectedComponentsWithStats(b, 8)
    markers, rings, comps = [], [], []
    for i in range(1, n):
        x, y, w, h, a = st[i]
        cx, cy = cen[i]
        comps.append((x, y, w, h, a, cx, cy, i))
        if 16 <= w <= 30 and 16 <= h <= 30 and a > 0.8 * w * h:
            markers.append((float(cx), float(cy), float((w + h) / 2)))
        elif 20 <= w <= 30 and abs(w - h) <= 2 and 0.12 * w * h < a < 0.6 * w * h:
            sub = (lab[y:y + h, x:x + w] == i)
            if not sub[h // 2, w // 2]:
                rings.append((float(cx), float(cy), float((w + h) / 4)))
    return markers, rings, comps, lab


def cluster(vals, gap):
    vals = sorted(vals)
    groups, cur = [], [vals[0]]
    for v in vals[1:]:
        if v - cur[-1] > gap:
            groups.append(cur); cur = [v]
        else:
            cur.append(v)
    groups.append(cur)
    return [float(np.mean(g)) for g in groups]


def rows_of(points, gap=8):
    ys = cluster([p[1] for p in points], gap)
    out = []
    for y in ys:
        row = sorted([p for p in points if abs(p[1] - y) <= gap], key=lambda p: p[0])
        out.append(row)
    return out


def main() -> None:
    img = cv2.imread(str(SRC))
    assert img is not None, SRC
    H0, W0 = img.shape[:2]
    markers, rings, comps, lab = detect(img)
    assert len(markers) == 28, f"28 ta marker kutilgan, topildi {len(markers)}"
    assert len(rings) == 202, f"202 ta doira kutilgan (40 ID + 56 + 68 + 18 + 20), topildi {len(rings)}"

    # --- bloklar (rasm pikseli) ---
    idp = [r for r in rings if r[0] < 235 and r[1] < 470]
    left = [r for r in rings if r[0] < 235 and r[1] > 540]
    mid = [r for r in rings if 300 < r[0] < 600]
    right = [r for r in rings if r[0] > 650]
    assert (len(idp), len(left), len(mid), len(right)) == (40, 56, 86, 20), (len(idp), len(left), len(mid), len(right))

    id_rows = rows_of(idp)                       # 10 qator, yozuvlari 1,2,...,9,0
    assert len(id_rows) == 10 and all(len(r) == 4 for r in id_rows)
    student_id = []                               # ustun -> [raqam 0..9]
    for col in range(4):
        by_digit = [None] * 10
        for ridx, row in enumerate(id_rows):
            digit = (ridx + 1) % 10               # 0-qator '1', ..., 8-qator '9', 9-qator '0'
            by_digit[digit] = row[col][:2]
        student_id.append(by_digit)

    left_rows = rows_of(left)
    assert len(left_rows) == 14 and all(len(r) == 4 for r in left_rows)
    mid_rows = rows_of(mid)
    assert len(mid_rows) == 20 and [len(r) for r in mid_rows] == [4] * 17 + [6] * 3
    right_rows = rows_of(right)
    assert len(right_rows) == 20 and all(len(r) == 1 for r in right_rows)

    answers_px = {}                               # field_no -> [(x,y),...]
    for q, row in enumerate(left_rows, start=1):  # 1..14
        answers_px[q] = [r[:2] for r in row]
    pitch = float(np.mean(np.diff([row[0][1] for row in left_rows[-4:]])))
    row14 = left_rows[-1]
    answers_px[15] = [(r[0], r[1] + pitch) for r in row14]      # kesilgan 15-qator (14 ning qadami bilan)
    for k, row in enumerate(mid_rows):            # 16..35
        answers_px[16 + k] = [r[:2] for r in row]
    for k, row in enumerate(right_rows):          # field 36..55 = 36(a),36(b),37(a)...
        answers_px[36 + k] = [row[0][:2]]
    assert sorted(answers_px) == list(range(1, 56))

    # --- 15-qator rasmini yig'ish (asl piksellardan) ---
    shift = int(round(pitch))
    canvas_img = cv2.copyMakeBorder(img, 0, EXTRA_BOTTOM, 0, 0, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    y14 = int(round(row14[0][1]))
    y0, y1 = y14 - 18, y14 + 18
    strip = img[y0:y1, 60:250].copy()             # 14-qator: yozuv + 4 doira
    # yozuvni (x<100) tozalab, "1" (14 dan) va "5" (5-qator yozuvidan) glyphlarini qo'yamiz
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    def glyphs(row_y):
        """Yozuv zonasida (x 70..100) ustunlar bo'yicha ajratilgan glyph qutilari (x, y, w, h)."""
        ry = int(round(row_y))
        zone = gray[ry - 14: ry + 15, 70:100] < 215
        cols = zone.any(axis=0)
        res, start = [], None
        for i, v in enumerate(list(cols) + [False]):
            if v and start is None:
                start = i
            elif not v and start is not None:
                sub = zone[:, start:i]
                rr = np.where(sub.any(axis=1))[0]
                res.append((70 + start, ry - 14 + int(rr[0]), i - start, int(rr[-1] - rr[0] + 1)))
                start = None
        return res
    g14 = glyphs(row14[0][1])
    g5 = glyphs(left_rows[4][0][1])
    assert len(g14) == 2 and len(g5) == 1, (g14, g5)
    strip[:, 0:100 - 60] = 255
    one_x, one_y, one_w, one_h = g14[0]
    four_x = g14[1][0]
    strip[one_y - y0:one_y - y0 + one_h, one_x - 60:one_x - 60 + one_w] = img[one_y:one_y + one_h, one_x:one_x + one_w]
    fx, fy, fw, fh = g5[0]
    # "5" ni 14 dagi ikkinchi raqam turgan joyga (pastki chiziq bo'yicha tekislab)
    base14 = g14[1][1] + g14[1][3]
    ty = base14 - fh - y0
    strip[ty:ty + fh, four_x - 60:four_x - 60 + fw] = img[fy:fy + fh, fx:fx + fw]
    ny0 = y0 + shift
    region = canvas_img[ny0:ny0 + (y1 - y0), 60:250]
    assert region.shape == strip.shape and region.min() >= 240, "15-qator joyi bo'sh bo'lishi kerak"
    canvas_img[ny0:ny0 + (y1 - y0), 60:250] = np.minimum(region, strip)
    cv2.imwrite(str(COMPOSED), canvas_img)

    # --- A4 ga joylashtirish ---
    HC, WC = canvas_img.shape[:2]
    s = CONTENT_W_PT / WC                         # pt / piksel
    x0 = (PAGE_W - CONTENT_W_PT) / 2
    top0 = (PAGE_H - HC * s) / 2

    def to_pt(px, py):                            # rasm pikseli -> PDF pt (pastdan)
        return (round(x0 + px * s, 2), round(PAGE_H - (top0 + py * s), 2))

    mk = {}
    xs = sorted({round(m[0]) for m in markers}); ys = sorted({round(m[1]) for m in markers})
    corner = {"TL": (xs[0], ys[0]), "TR": (xs[-1], ys[0]), "BL": (xs[0], ys[-1]), "BR": (xs[-1], ys[-1])}
    size_px = float(np.mean([m[2] for m in markers]))
    for name, (cx, cy) in corner.items():
        m = min(markers, key=lambda m: (m[0] - cx) ** 2 + (m[1] - cy) ** 2)
        mk[name] = [round(x0 + (m[0] - size_px / 2) * s, 2), round(top0 + (m[1] - size_px / 2) * s, 2), round(size_px * s, 2)]
    radius_px = float(np.mean([r[2] for r in rings])) - 0.8   # tashqi chetdan chiziq markaziga
    tpl = {
        "version": "titul_v2", "page": "A4", "page_pt": [PAGE_W, PAGE_H],
        "name_box": None,
        "markers": mk,
        "grid_markers": [list(to_pt(m[0], m[1])) for m in sorted(markers, key=lambda m: (round(m[1] / 20), m[0]))],
        "bubble_radius": round(radius_px * s, 2),
        "student_id": [[list(to_pt(*p)) for p in col] for col in student_id],
        "answers": {str(f): [list(to_pt(*p)) for p in pts] for f, pts in sorted(answers_px.items())},
    }
    OUT_JSON.write_text(json.dumps(tpl, indent=1))

    c = canvas.Canvas(str(OUT_PDF), pagesize=A4)
    c.setTitle("Milliy sertifikat — Matematika javob varaqasi (45 savol / 55 maydon)")
    c.drawImage(str(COMPOSED), x0, PAGE_H - top0 - HC * s, width=CONTENT_W_PT, height=HC * s, mask=None)
    c.showPage(); c.save()
    print("OK", OUT_JSON, OUT_PDF, f"scale={s:.4f}pt/px ({72 / s:.0f} dpi)", "bubble_r_pt=", tpl["bubble_radius"])


if __name__ == "__main__":
    main()
