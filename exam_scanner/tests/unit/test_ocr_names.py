import unittest

from omr.ocr import name_match_score


class NameMatchTests(unittest.TestCase):
    def test_same_with_apostrophe_variants(self):
        self.assertGreater(name_match_score("Abdullaxo'ja Bahodirov", "Abdullaxoja Bahodirov"), 0.95)
        self.assertGreater(name_match_score("G‘ayrat O‘ktamov", "Gayrat Oktamov"), 0.95)

    def test_order_independent(self):
        self.assertGreater(name_match_score("Bahodirov Abdullaxo'ja", "Abdullaxo'ja Bahodirov"), 0.95)

    def test_cyrillic_vs_latin(self):
        self.assertGreater(name_match_score("Абдуллахожа Баходиров", "Abdullaxoja Bahodirov"), 0.8)

    def test_small_ocr_error_still_close(self):
        self.assertGreater(name_match_score("Abdullaxoja Bahodirev", "Abdullaxo'ja Bahodirov"), 0.85)

    def test_different_people_low(self):
        self.assertLess(name_match_score("Ali Valiyev", "Abdullaxo'ja Bahodirov"), 0.5)

    def test_empty(self):
        self.assertEqual(name_match_score("", "Ali Valiyev"), 0.0)


if __name__ == "__main__":
    unittest.main()
