"""Isbot: yangi titul PDF -> to'ldirilgan varaq (kamera simulyatsiyasi) -> OMR -> 45 savol / 55 maydon + 4 xonali ID.
Ishga tushirish: python scripts/prove_45_55.py [chiqish.png]"""
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.services.grading import grade
from omr import layout
from omr.pipeline import scan_image
from tests.omr import synth

truth = synth.cycle_answers()
img = synth.camera(synth.make_sheet(truth, student_id="4821", seed=11), seed=11, angle=4, persp=0.04)
if len(sys.argv) > 1:
    cv2.imwrite(sys.argv[1], img)
o = scan_image(img, run_ocr=False)
assert o.status == "AUTO_OK", (o.status, o.reasons)
questions = {layout.field_to_question(a.q_no)[0] for a in o.answers}
mcq = [a for a in o.answers if layout.is_mcq(a.q_no)]
parts = [a for a in o.answers if not layout.is_mcq(a.q_no)]
key = synth.key_for(truth)
g = grade({a.q_no: (a.status, a.value) for a in o.answers}, key)
print(f"holat={o.status}  ID={o.student_id.text}")
print(f"raqamlangan savollar={len(questions)}  javob maydonlari={len(o.answers)}  (test={len(mcq)}, (a)/(b) qismlar={len(parts)})")
print("36–45:", ", ".join(f"{layout.field_label(a.q_no)}={'bo`yalgan' if a.value == 'T' else 'bo`sh'}" for a in parts))
print(f"o'qilgan == haqiqat: {all(a.value == truth[a.q_no] for a in o.answers)}")
print(f"baho (to'g'ri javoblar kaliti: har (a)/(b): T=bo'yalsin, N=bo'sh qolsin): to'g'ri={g.correct}/55, test={g.mcq_correct}/35, ochiq={g.open_correct}/20, bo'sh={g.blank}")
assert len(questions) == 45 and len(o.answers) == 55 and len(mcq) == 35 and len(parts) == 20 and o.student_id.text == "4821"
print("OK")
