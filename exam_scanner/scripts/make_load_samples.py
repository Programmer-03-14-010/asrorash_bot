"""Yuklama testi uchun namuna skanlar (turli ID li titullar). python scripts/make_load_samples.py"""
import sys
from pathlib import Path
import cv2
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.omr import synth

out = Path(__file__).resolve().parents[1] / "tests" / "load" / "samples"
out.mkdir(parents=True, exist_ok=True)
truth = synth.cycle_answers()   # 55 maydon
for i in range(6):
    sid = str(1000 + i)   # seed_load_data.py yaratadigan o'quvchi kodlari bilan mos
    img = synth.camera(synth.make_sheet(truth, student_id=sid, seed=i), seed=i, angle=(i % 5) - 2)
    cv2.imwrite(str(out / f"sheet_{sid}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 72])
print("tayyor", len(list(out.glob("*.jpg"))))
