import unittest

import numpy as np

from rasch import fit_rasch, scale_scores


def simulate(n=600, k=55, seed=1, sd=1.1):
    rng = np.random.default_rng(seed)
    th = rng.normal(0, sd, n)
    b = np.linspace(-2.2, 2.2, k)
    rng.shuffle(b)
    b -= b.mean()
    P = 1 / (1 + np.exp(-(th[:, None] - b[None, :])))
    return (rng.random((n, k)) < P).astype(float), th, b, rng


class RaschTests(unittest.TestCase):
    def test_recovers_item_difficulty_and_ability(self):
        X, th, b, _ = simulate()
        res = fit_rasch(X)
        self.assertTrue(res.converged, res.warnings)
        ok = ~np.isnan(res.difficulty)
        self.assertGreater(np.corrcoef(res.difficulty[ok], b[ok])[0, 1], 0.99)
        self.assertLess(np.sqrt(np.mean((res.difficulty[ok] - b[ok]) ** 2)), 0.15)
        self.assertAlmostEqual(float(np.nanmean(res.difficulty)), 0.0, places=6)   # identifikatsiya: o'rtacha b = 0
        g = ~res.person_extreme
        self.assertGreater(np.corrcoef(res.theta[g], th[g])[0, 1], 0.93)

    def test_harder_item_has_higher_difficulty_and_more_correct_means_higher_theta(self):
        X, _, _, _ = simulate(seed=3)
        res = fit_rasch(X)
        ok = ~np.isnan(res.difficulty)
        # past to'g'ri ulush = yuqori qiyinlik
        self.assertLess(np.corrcoef(res.item_p[ok], res.difficulty[ok])[0, 1], -0.98)
        # to'liq ma'lumotda theta ball bo'yicha qat'iy monoton
        for sc in np.unique(res.raw_score):
            self.assertEqual(len(set(np.round(res.theta[res.raw_score == sc], 6))), 1)
        means = [res.theta[res.raw_score == s][0] for s in np.unique(res.raw_score)]
        self.assertEqual(means, sorted(means))

    def test_item_difficulty_matters_when_item_sets_differ(self):
        """To'liq ma'lumotda ball yetarli statistika (bir xil ball = bir xil theta). Lekin savollar to'plami
        farq qilsa (noaniq javoblar tushib qolgan), qiyinlik hisobga olinadi: 20 ta eng qiyin savolda 10 ta topgan
        o'quvchi 20 ta eng oson savolda 10 ta topgandan yuqori."""
        X, _, _, _ = simulate(seed=5)
        res = fit_rasch(X)
        order = np.argsort(res.difficulty)
        a = np.full(X.shape[1], np.nan); a[order[-20:]] = [1] * 10 + [0] * 10
        c = np.full(X.shape[1], np.nan); c[order[:20]] = [1] * 10 + [0] * 10
        res2 = fit_rasch(np.vstack([X, a, c]))
        self.assertEqual(res2.raw_score[-1], res2.raw_score[-2])
        self.assertGreater(res2.theta[-2], res2.theta[-1] + 1.0)

    def test_extreme_scores_get_finite_adjusted_estimates(self):
        X, _, _, _ = simulate(n=200, seed=7)
        X = np.vstack([X, np.ones(X.shape[1]), np.zeros(X.shape[1])])
        res = fit_rasch(X)
        self.assertTrue(res.person_extreme[-1] and res.person_extreme[-2])
        self.assertTrue(np.isfinite(res.theta[-1]) and np.isfinite(res.theta[-2]))
        self.assertGreater(res.theta[-2], res.theta[~res.person_extreme].max() - 1e-9)
        self.assertLess(res.theta[-1], res.theta[~res.person_extreme].min() + 1e-9)

    def test_extreme_item_not_estimated(self):
        X, _, _, _ = simulate(n=100, seed=9)
        X[:, 0] = 1.0           # hamma to'g'ri topgan savol
        X[:, 1] = 0.0           # hech kim topolmagan
        res = fit_rasch(X)
        self.assertTrue(np.isnan(res.difficulty[0]) and np.isnan(res.difficulty[1]))
        self.assertTrue(res.item_extreme[0] and res.item_extreme[1])
        self.assertTrue(np.isfinite(res.difficulty[2:]).all())

    def test_missing_answers_are_ignored_not_wrong(self):
        X, _, _, rng = simulate(n=300, seed=11)
        Xm = X.copy()
        mask = rng.random(X.shape) < 0.08
        Xm[mask] = np.nan
        res = fit_rasch(Xm)
        ref = fit_rasch(X)
        ok = ~np.isnan(res.difficulty) & ~np.isnan(ref.difficulty)
        self.assertGreater(np.corrcoef(res.difficulty[ok], ref.difficulty[ok])[0, 1], 0.97)
        self.assertTrue((res.n_answered == (~mask).sum(axis=1)).all())

    def test_few_persons_warns_and_tiny_data_does_not_crash(self):
        X, _, _, _ = simulate(n=12, seed=2)
        res = fit_rasch(X)
        self.assertTrue(any(w.startswith("few_persons") for w in res.warnings), res.warnings)
        res0 = fit_rasch(np.ones((3, 5)))
        self.assertIn("insufficient_data", res0.warnings)
        res1 = fit_rasch(np.empty((0, 5)))
        self.assertEqual(res1.theta.shape, (0,))

    def test_scale_scores(self):
        th = np.array([-1.0, 0.0, 1.0, np.nan])
        s = scale_scores(th)
        self.assertAlmostEqual(s[1], 50.0, places=1)
        self.assertTrue(s[0] < s[1] < s[2] and np.isnan(s[3]))
        self.assertTrue(((s[:3] >= 0) & (s[:3] <= 75)).all())
        self.assertTrue((scale_scores(np.array([0.5, 0.5])) == 50).all())


if __name__ == "__main__":
    unittest.main()
