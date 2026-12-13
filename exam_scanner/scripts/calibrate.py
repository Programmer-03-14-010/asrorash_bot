"""Haqiqiy suratlar bo'yicha OMR aniqligini o'lchaydi va chegara tavsiya qiladi.
Foydalanish: python scripts/calibrate.py omr/calibration/dataset/ground_truth.json [--grid]"""
import json, sys
from pathlib import Path
import cv2
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from omr.config import OmrConfig
from omr.pipeline import scan_image

path = Path(sys.argv[1]); base = path.parent
data = json.loads(path.read_text())
cfg = OmrConfig()
rows = []   # (truth, fills dict)
invalid = 0
for item in data:
    img = cv2.imread(str(base / item["file"]))
    o = scan_image(img, cfg=cfg, run_ocr=False)
    if o.status == "INVALID_IMAGE":
        invalid += 1; print("INVALID", item["file"], o.reasons); continue
    for a in o.answers:
        if "T" in a.fills:   # (a)/(b) bitta doirali maydonlar bu kalibrlashda ishtirok etmaydi
            continue
        rows.append((item["answers"].get(str(a.q_no)), a.fills))
print(f"rasm: {len(data)}, yaroqsiz: {invalid}, doira-guruhlari: {len(rows)}")

def evaluate(t_blank, t_mark):
    fp = fn = ok = review = 0
    for truth, f in rows:
        L_ = "ABCDEF"[:len(f)]; v = [f[L] for L in L_]
        hi = [i for i, x in enumerate(v) if x >= t_mark]; unc = [i for i, x in enumerate(v) if t_blank < x < t_mark]
        if len(hi) == 1 and not unc: got = L_[hi[0]]
        elif not hi and not unc: got = None
        elif len(hi) >= 2: got = "MULTI"
        else: got = "UNC"
        if got == "UNC": review += 1
        elif got == truth: ok += 1
        elif truth in tuple(L_) and got in tuple(L_): fp += 1     # noto'g'ri harf
        elif truth in tuple(L_) and got is None: fn += 1                    # belgi o'tkazib yuborildi
        else: fp += 1
    n = len(rows)
    return dict(t_blank=t_blank, t_mark=t_mark, acc=ok / n, fp=fp / n, fn=fn / n, review=review / n)

cur = evaluate(cfg.t_blank, cfg.t_mark)
print("joriy:", {k: round(v, 4) for k, v in cur.items()})
best = None
for tb in [x / 100 for x in range(4, 25, 2)]:
    for tm in [x / 100 for x in range(35, 86, 5)]:
        r = evaluate(tb, tm)
        key = (r["fp"], r["fn"], r["review"])
        if best is None or key < best[0]: best = (key, r)
print("tavsiya (avval FP, keyin FN, keyin review ni minimallashtiradi):", {k: round(v, 4) for k, v in best[1].items()})
