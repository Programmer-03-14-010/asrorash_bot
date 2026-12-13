"""OMR tezligini o'lchash (sintetik suratlar). Ishga tushirish: python scripts/bench_omr.py [N]
Natija bitta CPU yadrosi uchun; haqiqiy telefon suratlarida (4000x3000) vaqt boshqacha bo'lishi mumkin."""
import statistics, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from omr.pipeline import scan_image
from tests.omr import synth

n = int(sys.argv[1]) if len(sys.argv) > 1 else 10
truth = synth.cycle_answers()
imgs = [synth.camera(synth.make_sheet(truth, seed=i), seed=i, angle=(i % 9) - 4) for i in range(min(n, 5))]
times = []
for i in range(n):
    t = time.perf_counter(); o = scan_image(imgs[i % len(imgs)], run_ocr=False); times.append(time.perf_counter() - t)
    assert o.status == "AUTO_OK", o.reasons
times.sort()
print(f"N={n} rasm={imgs[0].shape[1]}x{imgs[0].shape[0]}  o'rtacha={statistics.mean(times):.2f}s  p50={times[len(times)//2]:.2f}s  p95={times[int(len(times)*.95)-1]:.2f}s")
print(f"=> 1 yadro: ~{60/statistics.mean(times):.0f} skan/daqiqa (OCRsiz)")
