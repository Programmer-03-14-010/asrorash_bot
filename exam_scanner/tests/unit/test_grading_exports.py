import io
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime

from backend.services import exports
from backend.services.grading import (
    ANSWERED, BLANK, MULTIPLE, UNCERTAIN, GradingError, assign_ranks, grade, stats,
)

from omr import layout

KEY = {q: (layout.letters_for(q)[q % len(layout.letters_for(q))] if layout.is_mcq(q) else "T") for q in layout.ALL_FIELDS}


def wrong_letter(q):
    L = layout.letters_for(q)
    return L[(L.index(KEY[q]) + 1) % len(L)] if layout.is_mcq(q) else None


def answers_from(fn):
    return {q: fn(q) for q in layout.ALL_FIELDS}


def miss(q):   # xato javob: test savolida boshqa harf, (a)/(b) da belgilanmagan = BLANK
    w = wrong_letter(q)
    return (ANSWERED, w) if w else (BLANK, None)


class GradeTests(unittest.TestCase):
    def test_all_correct(self):
        g = grade(answers_from(lambda q: (ANSWERED, KEY[q])), KEY, 55)
        self.assertEqual((g.total, g.correct, g.wrong, g.blank, g.multiple, g.uncertain, g.percent), (55, 55, 0, 0, 0, 0, 100.0))
        self.assertEqual((g.mcq_correct, g.open_correct), (35, 20))

    def test_all_wrong_and_blank_counts_as_incorrect(self):
        g = grade(answers_from(miss), KEY, 55)
        self.assertEqual((g.correct, g.percent), (0, 0.0))
        self.assertEqual(g.wrong, 35)      # test savollari: boshqa harf
        self.assertEqual(g.blank, 20)      # (a)/(b) belgilanmagan = to'g'ri emas
        self.assertEqual(g.incorrect_total, 55)   # bo'sh javob noto'g'ri hisoblanadi

    def test_open_parts_are_graded_separately(self):
        def f(q):
            if q == layout.question_to_field(36, "a"): return (ANSWERED, "T")     # 36(a) to'g'ri
            if q == layout.question_to_field(36, "b"): return (BLANK, None)       # 36(b) to'g'ri emas
            if q == layout.question_to_field(45, "b"): return (ANSWERED, "T")
            return miss(q)
        g = grade(answers_from(f), KEY, 55)
        self.assertEqual((g.correct, g.open_correct, g.mcq_correct), (2, 2, 0))
        by = {q: ok for q, _s, _v, ok in g.per_question}
        self.assertTrue(by[36] and by[55])
        self.assertFalse(by[37])

    def test_mixed_and_formula(self):
        def f(q):
            if q <= 20: return (ANSWERED, KEY[q])
            if q <= 25: return miss(q) if layout.is_mcq(q) else (BLANK, None)
            if q <= 30: return (BLANK, None)
            if q <= 33: return (MULTIPLE, None)
            if q <= 35: return (UNCERTAIN, None)
            return (ANSWERED, KEY[q])      # 36..55 hammasi to'g'ri
        g = grade(answers_from(f), KEY, 55)
        self.assertEqual((g.correct, g.wrong, g.blank, g.multiple, g.uncertain), (40, 5, 5, 3, 2))
        self.assertEqual(g.correct + g.wrong + g.blank + g.multiple + g.uncertain, 55)
        self.assertEqual(g.percent, 72.73)

    def test_uncertain_is_not_counted_wrong_and_is_missing_for_rasch(self):
        g = grade(answers_from(lambda q: (UNCERTAIN, None)), KEY, 55)
        self.assertEqual((g.wrong, g.uncertain, g.correct), (0, 55, 0))
        self.assertTrue(all(v is None for v in g.responses().values()))

    def test_ef_options_only_for_33_35(self):
        a = answers_from(lambda q: (ANSWERED, KEY[q]))
        key = dict(KEY); key[34] = "F"; a[34] = (ANSWERED, "F")
        self.assertEqual(grade(a, key, 55).correct, 55)
        a[5] = (ANSWERED, "E")                                   # 5-savolda E yo'q
        with self.assertRaises(GradingError): grade(a, KEY, 55)
        a[5] = (ANSWERED, KEY[5]); a[40] = (ANSWERED, "A")       # (a)/(b) da faqat 'T'
        with self.assertRaises(GradingError): grade(a, KEY, 55)

    def test_open_part_key_can_require_blank(self):
        """Kalit 'N' bo'lsa (a)/(b) BO'SH qolishi to'g'ri; bo'yalsa xato. Kalit 'T' bo'lsa — aksincha."""
        f36a, f36b = layout.question_to_field(36, "a"), layout.question_to_field(36, "b")
        key = dict(KEY); key[f36a] = "T"; key[f36b] = "N"
        base = answers_from(miss)
        # 36(a) bo'yalgan (T kalit: to'g'ri), 36(b) bo'sh (N kalit: to'g'ri)
        a1 = {**base, f36a: (ANSWERED, "T"), f36b: (BLANK, None)}
        g1 = grade(a1, key)
        by = {q: ok for q, _s, _v, ok in g1.per_question}
        self.assertTrue(by[f36a] and by[f36b])
        # teskarisi: 36(a) bo'sh (T kalit: ball yo'q), 36(b) bo'yalgan (N kalit: xato)
        a2 = {**base, f36a: (BLANK, None), f36b: (ANSWERED, "T")}
        g2 = grade(a2, key)
        by2 = {q: ok for q, _s, _v, ok in g2.per_question}
        self.assertFalse(by2[f36a]); self.assertFalse(by2[f36b])
        self.assertEqual(g1.open_correct - g2.open_correct, 2)
        self.assertEqual(g2.correct + g2.wrong + g2.blank + g2.multiple + g2.uncertain, 55)
        with self.assertRaises(GradingError):   # kalitda 36(a) uchun 'A' bo'lishi mumkin emas
            grade(base, {**key, f36a: "A"})
        # Rasch uchun: 'N' kalitli bo'sh qism = 1 (to'g'ri)
        self.assertEqual(g1.responses()[f36b], 1)
        self.assertEqual(g2.responses()[f36b], 0)
        # noaniq qism = ma'lumot yo'q
        self.assertIsNone(grade({**base, f36a: (UNCERTAIN, None)}, key).responses()[f36a])

    def test_old_90_format_rejected(self):
        with self.assertRaises(GradingError): grade({q: (ANSWERED, "A") for q in range(1, 91)}, {q: "A" for q in range(1, 91)}, 90)

    def test_rejects_incomplete_or_bad(self):
        a = answers_from(lambda q: (ANSWERED, KEY[q]))
        b = dict(a); del b[7]
        with self.assertRaises(GradingError): grade(b, KEY, 55)
        with self.assertRaises(GradingError): grade({**a, 3: ("X", None)}, KEY, 55)
        with self.assertRaises(GradingError): grade({**a, 3: (ANSWERED, "E")}, KEY, 55)
        with self.assertRaises(GradingError): grade(a, {q: v for q, v in KEY.items() if q != 55}, 55)


class RankStatsTests(unittest.TestCase):
    def test_competition_ranking_with_ties(self):
        r = assign_ranks([(1, 80), (2, 90), (3, 80), (4, 70), (5, 90), (6, 10)])
        self.assertEqual(r, {2: 1, 5: 1, 1: 3, 3: 3, 4: 5, 6: 6})

    def test_empty(self):
        self.assertEqual(assign_ranks([]), {})
        self.assertEqual(stats([], 55)["participants"], 0)

    def test_stats(self):
        s = stats([55, 28, 0], 55)
        self.assertEqual((s["max"], s["min"], s["avg"], s["participants"]), (55, 0, 27.67, 3))


ROWS = [
    exports.ResultRow(1, "1234", "Abdullaxo'ja Bahodirov", 53, 2, 0, 0, 0, 96.36, "0042", datetime(2026, 12, 5, 10, 0)),
    exports.ResultRow(2, "4321", "=HYPERLINK(\"x\") Ali", 40, 10, 3, 1, 1, 72.73, "0042", datetime(2026, 12, 5, 10, 5)),
]
SUMMARY = stats([53, 40], 55)


class ExportTests(unittest.TestCase):
    def test_csv(self):
        data = exports.to_csv(ROWS).decode("utf-8-sig")
        lines = data.strip().splitlines()
        self.assertEqual(lines[0].split(",")[:3], ["O'rin", "O'quvchi ID (4 xonali)", "Ism-familiya"])
        self.assertIn("Abdullaxo'ja Bahodirov", lines[1])
        self.assertIn("'=HYPERLINK", data)  # formula injection bloklangan

    def test_xlsx_roundtrip(self):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(exports.to_xlsx(ROWS, SUMMARY, "Test 0042")))
        ws = wb["Natijalar"]
        self.assertEqual([c.value for c in ws[1]][:10], exports.HEADERS[:10])
        self.assertEqual(ws["A2"].value, 1)
        self.assertEqual(ws["D2"].value, 53)
        self.assertEqual([c.value for c in ws[1]][11:15], ["1–35 to'g'ri", "36–45 to'g'ri qismlar (a/b)", "Rasch theta (logit)", "Ball (0–75)"])
        self.assertTrue(str(ws["C3"].value).startswith("'="))
        self.assertEqual(wb["Statistika"]["B2"].value, 2)

    @unittest.skipUnless(shutil.which("pdftotext"), "poppler kerak")
    def test_pdf_valid_and_contains_data(self):
        data = exports.to_pdf(ROWS, SUMMARY, "Test 0042 — Matematika", datetime(2026, 12, 5, 11, 0))
        self.assertTrue(data.startswith(b"%PDF"))
        with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
            f.write(data); f.flush()
            txt = subprocess.run(["pdftotext", f.name, "-"], capture_output=True, text=True).stdout
        self.assertIn("Abdullaxo'ja Bahodirov", txt)
        self.assertIn("96.36%", txt)

    def test_pdf_many_rows_paginates(self):
        rows = [exports.ResultRow(i, f"{1000 + i}", f"Talaba Nomi{i}", 50, 5, 0, 0, 0, 90.91, "0042", None) for i in range(1, 400)]
        data = exports.to_pdf(rows, stats([50] * 399, 55), "Katta test", datetime(2026, 12, 5))
        self.assertGreater(data.count(b"/Type /Page\n") + data.count(b"/Type /Page "), 3)

    def test_safe_filename(self):
        self.assertEqual(exports.safe_filename("../../etc/passwd"), "etc_passwd")
        self.assertEqual(exports.safe_filename("Test 0042!"), "Test_0042")


if __name__ == "__main__":
    unittest.main()
