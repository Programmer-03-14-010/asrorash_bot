import unittest

from rasch import display_score, level_for


class Levels(unittest.TestCase):
    def test_boundaries(self):
        cases = {100: "A+", 70: "A+", 69.96: "A+", 69.9: "A", 65: "A", 64.9: "B+", 60: "B+", 59.9: "B", 55: "B",
                 54.9: "C+", 50: "C+", 49.9: "C", 46: "C", 45.9: "Berilmaydi", 0: "Berilmaydi"}
        for score, level in cases.items():
            self.assertEqual(level_for(score), level, score)

    def test_not_computed(self):
        self.assertEqual(level_for(None), "—")
        self.assertEqual(level_for(float("nan")), "—")


class DisplayScore(unittest.TestCase):
    def test_few_persons_uses_share_scale(self):
        # 30 dan kam qatnashchi: ball = 75 * to'g'ri/55, taxminiy
        self.assertEqual(display_score(55.0, 55, 55, 5), (75.0, True))
        self.assertEqual(display_score(None, 0, 55, 1), (0.0, True))
        sc, approx = display_score(None, 44, 55, 1)
        self.assertEqual((sc, approx, level_for(sc)), (60.0, True, "B+"))

    def test_many_persons_uses_rasch(self):
        self.assertEqual(display_score(66.04, 40, 55, 30), (66.0, False))
        self.assertEqual(level_for(display_score(66.04, 40, 55, 30)[0]), "A")
        # Rasch hali hisoblanmagan bo'lsa ham daraja chiqadi (taxminiy)
        self.assertEqual(display_score(None, 33, 55, 100)[1], True)
