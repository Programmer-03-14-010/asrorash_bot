import random
import shutil
import unittest

import cv2
import numpy as np

from omr.answer_reader import ANSWERED, BLANK, MULTIPLE, UNCERTAIN
from omr.pipeline import AUTO_OK, INVALID_IMAGE, NEEDS_REVIEW, scan_image
from omr import layout
from tests.omr import synth

TRUTH = synth.cycle_answers()


def silent_wrong(outcome, truth):
    """Xavfli xato: aniq javob sifatida NOTO'G'RI harf qaytarilgan holatlar."""
    return [a.q_no for a in outcome.answers
            if a.status == ANSWERED and truth.get(a.q_no) is not None and a.value != truth[a.q_no]]


@unittest.skipUnless(shutil.which("pdftoppm"), "pdftoppm (poppler) kerak")
class PipelineTests(unittest.TestCase):
    def scan(self, img):
        return scan_image(img, run_ocr=False)

    def assert_perfect(self, o, truth=TRUTH, sid="1234"):
        self.assertEqual(o.status, AUTO_OK, (o.reasons, o.quality))
        self.assertEqual([a.value for a in o.answers], [truth[q] for q in layout.ALL_FIELDS])
        self.assertEqual(o.student_id.text, sid)

    # ---- 55 maydonning hammasi aniq o'qiladi (kalit bilan taqqoslash grading testida) ----
    def test_clean_digital(self):
        self.assert_perfect(self.scan(synth.make_sheet(TRUTH)))

    def test_camera_conditions(self):
        for seed, kw in enumerate([
            dict(angle=0), dict(angle=6), dict(angle=-9, persp=0.06), dict(angle=3, light=0.4),
            dict(angle=-4, blur=1.5), dict(angle=5, noise=5, jpeg=45), dict(angle=2, scale=0.7),
        ]):
            with self.subTest(kw=kw):
                self.assert_perfect(self.scan(synth.camera(synth.make_sheet(TRUTH, seed=seed), seed=seed, **kw)))

    def test_upside_down_and_landscape(self):
        base = synth.make_sheet(TRUTH)
        self.assert_perfect(self.scan(synth.camera(base, seed=1, angle=180)))
        self.assert_perfect(self.scan(synth.camera(base, seed=2, rot90=1)))
        self.assert_perfect(self.scan(synth.camera(base, seed=3, rot90=3)))

    # ---- bo'yalish turlari ----
    def test_special_marks_never_silently_wrong(self):
        truth = dict(TRUTH)
        ans = dict(TRUTH)
        ans[3] = [TRUTH[3], "A" if TRUTH[3] != "A" else "B"]  # ikki doira
        ans[4] = None                                        # bo'sh
        ans[1] = None
        ans[2] = None
        ans[5] = None
        ans[6] = None
        special = {
            (1, TRUTH[1]): "light",
            (2, TRUTH[2]): "partial",
            (5, TRUTH[5]): "smudge",   # o'chirilgan iz...
            (6, TRUTH[6]): "dot",
        }
        # q5: o'chirilgan iz + yangi to'liq bo'yalgan boshqa doira
        other5 = "A" if TRUTH[5] != "A" else "B"
        ans[5] = other5
        truth[5] = other5
        o = self.scan(synth.camera(synth.make_sheet(ans, special=special), seed=5, angle=3))
        by = {a.q_no: a for a in o.answers}
        self.assertEqual(by[3].status, MULTIPLE)
        self.assertEqual(by[4].status, BLANK)
        self.assertEqual(by[1].status, UNCERTAIN, by[1])        # juda yengil
        self.assertEqual(by[2].status, UNCERTAIN, by[2])        # qisman
        self.assertIn(by[5].status, (ANSWERED, UNCERTAIN), by[5])  # o'chirilgan + qayta bo'yalgan
        self.assertIn(by[6].status, (BLANK, UNCERTAIN), by[6])  # nuqta
        self.assertEqual(silent_wrong(o, truth), [])
        self.assertEqual(o.status, NEEDS_REVIEW)               # noaniq javob -> admin review
        self.assertTrue(any(r.startswith("uncertain_answers") for r in o.reasons))

    def test_all_blank_sheet(self):
        o = self.scan(synth.camera(synth.make_sheet({q: None for q in layout.ALL_FIELDS}), seed=1, angle=2))
        self.assertTrue(all(a.status == BLANK for a in o.answers))

    def test_every_status_is_single(self):
        o = self.scan(synth.make_sheet(TRUTH))
        self.assertEqual(len(o.answers), 55)
        self.assertEqual(sum(o.counts.values()), 55)
        self.assertEqual([a.q_no for a in o.answers], list(layout.ALL_FIELDS))

    # ---- yaroqsiz rasmlar ----
    def test_cropped_marker_rejected(self):
        img = synth.camera(synth.make_sheet(TRUTH), seed=1, scale=0.95, canvas=(2200, 1700))
        h, w = img.shape[:2]
        img = img[:, : int(w * 0.80)]   # o'ng tomon kesilgan
        o = self.scan(img)
        self.assertEqual(o.status, INVALID_IMAGE)
        self.assertEqual(silent_wrong(o, TRUTH), [])

    def test_heavy_blur_rejected(self):
        o = self.scan(synth.camera(synth.make_sheet(TRUTH), seed=1, blur=7.0))
        self.assertEqual(o.status, INVALID_IMAGE, o.quality)
        self.assertEqual(o.answers, [])

    def test_too_dark_rejected(self):
        o = self.scan(synth.camera(synth.make_sheet(TRUTH), seed=1, gain=0.22, noise=1))
        self.assertEqual(o.status, INVALID_IMAGE, o.quality)

    def test_not_a_sheet(self):
        rng = np.random.default_rng(1)
        o = self.scan(rng.integers(0, 255, (1600, 1200, 3), dtype=np.uint8))
        self.assertEqual(o.status, INVALID_IMAGE)
        o2 = self.scan(np.full((1600, 1200, 3), 200, np.uint8))
        self.assertEqual(o2.status, INVALID_IMAGE)

    def test_low_resolution(self):
        o = self.scan(cv2.resize(synth.camera(synth.make_sheet(TRUTH), seed=1), (400, 520)))
        self.assertEqual(o.status, INVALID_IMAGE)
        self.assertIn("low_resolution", o.reasons)

    # ---- ID ----
    def test_student_id_variants(self):
        for sid in ("1000", "9999", "1029", "4857"):
            o = self.scan(synth.camera(synth.make_sheet(TRUTH, student_id=sid), seed=2, angle=4))
            self.assertEqual(o.student_id.text, sid)

    def test_missing_id_column_goes_to_review(self):
        o = self.scan(synth.camera(synth.make_sheet(TRUTH, student_cols_skip=(2,)), seed=2))
        self.assertEqual(o.student_id.text, "12?4")
        self.assertEqual(o.status, NEEDS_REVIEW)
        self.assertIn("student_id_unreadable", o.reasons)

    def test_two_marks_in_id_column_goes_to_review(self):
        img = synth.make_sheet(TRUTH)
        synth.draw_mark(img, synth.tpl().student_id[3][9], "full")  # 4-ustunda ikkinchi raqam
        o = self.scan(synth.camera(img, seed=2))
        self.assertEqual(o.student_id.text[3], "?")
        self.assertEqual(o.status, NEEDS_REVIEW)


@unittest.skipUnless(shutil.which("pdftoppm"), "pdftoppm (poppler) kerak")
class NewFormatTests(unittest.TestCase):
    """45 savol / 55 maydon: 36–45 ning (a)/(b) qismlari alohida, 15-savol, 33–35 da E/F, 4 xonali ID."""

    def scan(self, img):
        return scan_image(img, run_ocr=False)

    def test_template_has_55_fields_and_4_digit_id(self):
        t = synth.tpl()
        self.assertEqual(len(t.answers), 55)
        self.assertEqual(t.question_count, 45)
        self.assertEqual(len(t.student_id), 4)
        self.assertEqual([len(t.answers[f]) for f in (1, 15, 32, 33, 35, 36, 55)], [4, 4, 4, 6, 6, 1, 1])
        self.assertFalse(hasattr(t, "test_id"))

    def test_each_part_is_recorded_separately(self):
        ans = {f: None for f in layout.ALL_FIELDS}
        ans[layout.question_to_field(36, "a")] = "T"      # 36(a) to'g'ri, 36(b) bo'sh
        ans[layout.question_to_field(40, "b")] = "T"      # 40(a) bo'sh, 40(b) to'g'ri
        ans[layout.question_to_field(45, "a")] = "T"
        ans[layout.question_to_field(45, "b")] = "T"
        o = self.scan(synth.camera(synth.make_sheet(ans), seed=3, angle=2))
        by = {layout.field_label(a.q_no): a for a in o.answers}
        for lab, want in {"36(a)": ANSWERED, "36(b)": BLANK, "40(a)": BLANK, "40(b)": ANSWERED,
                          "45(a)": ANSWERED, "45(b)": ANSWERED, "37(a)": BLANK}.items():
            self.assertEqual(by[lab].status, want, lab)
        self.assertEqual(by["36(a)"].value, "T")
        self.assertEqual(len(o.answers), 55)

    def test_question_15_and_ef_options(self):
        ans = {f: None for f in layout.ALL_FIELDS}
        ans.update({15: "D", 14: "A", 16: "C", 33: "E", 34: "F", 35: "A", 32: "D"})
        o = self.scan(synth.camera(synth.make_sheet(ans), seed=4, angle=-3))
        by = {a.q_no: a for a in o.answers}
        for f in (14, 15, 16, 32, 33, 34, 35):
            self.assertEqual((by[f].status, by[f].value), (ANSWERED, ans[f]), f)
        self.assertEqual(by[1].status, BLANK)

    def test_part_two_marks_not_possible_but_half_mark_goes_to_review(self):
        f = layout.question_to_field(38, "a")
        ans = {x: None for x in layout.ALL_FIELDS}
        o = self.scan(synth.camera(synth.make_sheet(ans, special={(f, "T"): "light"}), seed=5))
        by = {a.q_no: a for a in o.answers}
        self.assertEqual(by[f].status, UNCERTAIN)
        self.assertEqual(o.status, NEEDS_REVIEW)

    def test_all_55_fields_every_camera_condition(self):
        truth = synth.cycle_answers()
        for seed, kw in enumerate([dict(angle=0), dict(angle=7, persp=0.05), dict(angle=-8, light=0.4, jpeg=50)]):
            o = self.scan(synth.camera(synth.make_sheet(truth, seed=seed), seed=seed, **kw))
            self.assertEqual(o.status, AUTO_OK, (kw, o.reasons))
            self.assertEqual([a.value for a in o.answers], [truth[f] for f in layout.ALL_FIELDS], kw)


@unittest.skipUnless(shutil.which("pdftoppm"), "pdftoppm (poppler) kerak")
class RegressionMetricsTests(unittest.TestCase):
    """Sintetik regressiya metrikasi. Bu HAQIQIY aniqlik emas (haqiqiy suratlar bilan o'lchanishi shart)."""

    def test_random_conditions(self):
        rng = random.Random(42)
        total = tp = fp = fn = silent = 0
        for i in range(10):
            truth = {q: rng.choice(layout.letters_for(q)) for q in layout.ALL_FIELDS}
            for q in rng.sample(list(layout.ALL_FIELDS), 6):
                truth[q] = None  # ataylab bo'sh qoldirilgan
            img = synth.make_sheet(truth, seed=i)
            img = synth.camera(img, seed=i, angle=rng.uniform(-10, 10), persp=rng.uniform(0.01, 0.06),
                               blur=rng.choice([0, 0.8, 1.4]), light=rng.uniform(0.1, 0.4),
                               noise=rng.uniform(1, 5), jpeg=rng.choice([95, 70, 50]))
            o = scan_image(img, run_ocr=False)
            self.assertNotEqual(o.status, INVALID_IMAGE, (i, o.reasons, o.quality))
            for a in o.answers:
                t = truth[a.q_no]
                total += 1
                if a.status == ANSWERED:
                    if a.value == t:
                        tp += 1
                    else:
                        fp += 1
                        silent += 1
                elif t is not None:
                    fn += 1   # noaniq/boshqa status (review'ga tushadi, xato emas)
        print(f"\n[sintetik regressiya] savollar={total} to'g'ri={tp} jim_xato={silent} review/boshqa={fn}")
        self.assertEqual(silent, 0)
        self.assertGreaterEqual(tp / (total - 60), 0.99)  # 10 varaq x 6 bo'sh maydon


if __name__ == "__main__":
    unittest.main()
