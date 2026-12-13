"""Dixotomik Rasch modeli: P(to'g'ri) = 1 / (1 + exp(-(theta_n - b_i))).

Hisoblash: JMLE (birgalikdagi maksimal ehtimollik) Nyuton iteratsiyalari bilan.
Hisobga olinadigan narsalar:
  * har bir o'quvchining to'g'ri javoblari SONI va qaysi savollarga javob berganligi (savol qiyinligi orqali);
  * savol qiyinligi (b, logit) — barcha o'quvchilarning shu savolga javoblaridan; o'rtacha b = 0 (identifikatsiya);
  * noaniq (UNCERTAIN) javoblar = yo'q ma'lumot (NaN): ehtimollikka kirmaydi;
  * bo'sh / ko'p belgilangan / xato javob = 0, to'g'ri = 1;
  * ekstremal ballar (hammasi to'g'ri yoki hammasi xato) — qiyinlik/qobiliyat taxmin qilinmaydi,
    o'quvchi uchun 0.3 tuzatish qoidasi bilan chekli baho beriladi, savol uchun NULL qoladi;
  * JMLE siljishi uchun (L-1)/L tuzatish.
"""
from __future__ import annotations

import warnings as warnings_mod
from dataclasses import dataclass, field

import numpy as np

EPS = 1e-9
MIN_PERSONS_WARN = 30     # bundan kam o'quvchida baholar beqaror: ogohlantirish (hisob baribir bajariladi)
MAX_ITER = 200
TOL = 1e-5
EXTREME_ADJ = 0.3


@dataclass
class RaschResult:
    difficulty: np.ndarray           # (items,)  NaN = baholanmadi (ekstremal)
    difficulty_se: np.ndarray
    theta: np.ndarray                # (persons,) NaN = baholanmadi (javob yo'q)
    theta_se: np.ndarray
    raw_score: np.ndarray            # to'g'ri javoblar soni
    n_answered: np.ndarray           # aniq (NaN bo'lmagan) javoblar soni
    person_extreme: np.ndarray       # bool
    item_extreme: np.ndarray         # bool
    item_p: np.ndarray               # to'g'ri javob ulushi (NaN = javob yo'q)
    item_n: np.ndarray
    person_infit: np.ndarray
    person_outfit: np.ndarray
    item_infit: np.ndarray
    item_outfit: np.ndarray
    converged: bool
    iterations: int
    reliability: float | None
    warnings: list[str] = field(default_factory=list)


def _prob(theta: np.ndarray, b: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-(theta[:, None] - b[None, :])))


def _extreme_theta(score: float, b: np.ndarray, mask_row: np.ndarray) -> tuple[float, float]:
    """Ekstremal ball uchun theta: 0.3 (yoki L-0.3) bilan tuzatilgan ball bo'yicha Nyuton."""
    bb = b[mask_row]
    L = len(bb)
    if L == 0:
        return float("nan"), float("nan")
    r = EXTREME_ADJ if score <= 0 else L - EXTREME_ADJ
    th = float(np.log(r / (L - r)))
    for _ in range(100):
        p = 1 / (1 + np.exp(-(th - bb)))
        info = float((p * (1 - p)).sum())
        step = (r - p.sum()) / max(info, EPS)
        step = float(np.clip(step, -1.0, 1.0))
        th += step
        if abs(step) < 1e-7:
            break
    p = 1 / (1 + np.exp(-(th - bb)))
    return th, float(1 / np.sqrt(max((p * (1 - p)).sum(), EPS)))


def fit_rasch(X: np.ndarray, *, max_iter: int = MAX_ITER, tol: float = TOL) -> RaschResult:
    """X: (o'quvchilar x savollar), qiymatlar 1.0 / 0.0 / NaN (ma'lumot yo'q)."""
    X = np.asarray(X, dtype=float)
    if X.ndim != 2:
        raise ValueError("X_must_be_2d")
    N, K = X.shape
    obs = ~np.isnan(X)
    X0 = np.where(obs, X, 0.0)
    warnings: list[str] = []

    r = X0.sum(axis=1)                  # to'g'ri soni
    L = obs.sum(axis=1)                 # aniq javoblar soni
    p_ext = (L == 0) | (r == 0) | (r == L)

    # ekstremal savollarni iteratsiyada ishlatmaymiz; ekstremal o'quvchilar ham. Ular chiqarib tashlangach
    # yangi ekstremallar paydo bo'lishi mumkin — barqarorlashguncha takrorlaymiz.
    use_p = ~p_ext
    use_i = np.ones(K, bool)
    for _ in range(K + N):
        sub = obs[np.ix_(use_p, use_i)]
        xs = X0[np.ix_(use_p, use_i)]
        s_i = xs.sum(axis=0)
        n_i = sub.sum(axis=0)
        i_ext = (n_i == 0) | (s_i == 0) | (s_i == n_i)
        r_p = xs.sum(axis=1)
        l_p = sub.sum(axis=1)
        p_bad = (l_p == 0) | (r_p == 0) | (r_p == l_p)
        if not i_ext.any() and not p_bad.any():
            break
        idx_i = np.where(use_i)[0]
        idx_p = np.where(use_p)[0]
        use_i[idx_i[i_ext]] = False
        use_p[idx_p[p_bad]] = False
        if not use_i.any() or not use_p.any():
            break

    item_ext = ~use_i
    difficulty = np.full(K, np.nan)
    difficulty_se = np.full(K, np.nan)
    theta = np.full(N, np.nan)
    theta_se = np.full(N, np.nan)
    converged, iters = False, 0

    if use_i.sum() >= 2 and use_p.sum() >= 2:
        ii, pp = np.where(use_i)[0], np.where(use_p)[0]
        M = obs[np.ix_(pp, ii)].astype(float)
        Y = X0[np.ix_(pp, ii)]
        rr, ss, nn = Y.sum(axis=1), Y.sum(axis=0), M.sum(axis=0)
        ll = M.sum(axis=1)
        b = np.log((nn - ss) / ss)
        b -= b.mean()
        th = np.log(rr / (ll - rr))
        for it in range(1, max_iter + 1):
            iters = it
            P = _prob(th, b)
            W = P * (1 - P) * M
            # o'quvchilar
            step_t = np.clip((rr - (P * M).sum(axis=1)) / np.maximum(W.sum(axis=1), EPS), -1.0, 1.0)
            th_new = th + step_t
            P = _prob(th_new, b)
            W = P * (1 - P) * M
            step_b = np.clip(((P * M).sum(axis=0) - ss) / np.maximum(W.sum(axis=0), EPS), -1.0, 1.0)
            b_new = b + step_b
            b_new -= b_new.mean()
            delta = max(float(np.abs(th_new - th).max()), float(np.abs(b_new - b).max()))
            th, b = th_new, b_new
            if delta < tol:
                converged = True
                break
        # JMLE siljish tuzatishi
        Lbar = float(ll.mean())
        if Lbar > 1:
            corr = (Lbar - 1) / Lbar
            b = b * corr
            # theta ni siljitmaymiz: b qotirilgach quyida qayta hisoblanadi
            b -= b.mean()
        # b qotirilgach theta ni qayta hisoblash (aniq SE bilan)
        for k, row in enumerate(pp):
            m = M[k] > 0
            t = float(th[k])
            for _ in range(100):
                pr = 1 / (1 + np.exp(-(t - b[m])))
                info = float((pr * (1 - pr)).sum())
                st = float(np.clip((rr[k] - pr.sum()) / max(info, EPS), -1.0, 1.0))
                t += st
                if abs(st) < 1e-8:
                    break
            pr = 1 / (1 + np.exp(-(t - b[m])))
            theta[row] = t
            theta_se[row] = 1 / np.sqrt(max(float((pr * (1 - pr)).sum()), EPS))
        P = _prob(np.where(np.isnan(theta[pp]), 0, theta[pp]), b)
        Wf = (P * (1 - P) * M).sum(axis=0)
        difficulty[ii] = b
        difficulty_se[ii] = 1 / np.sqrt(np.maximum(Wf, EPS))
        if not converged:
            warnings.append("not_converged")
    else:
        warnings.append("insufficient_data")

    # ekstremal o'quvchilar uchun tuzatilgan baho (savol qiyinliklari bor bo'lsa)
    have_b = ~np.isnan(difficulty)
    for n in range(N):
        if np.isnan(theta[n]) and L[n] > 0:
            mask = obs[n] & have_b
            if mask.any():
                theta[n], theta_se[n] = _extreme_theta(r[n] if mask.sum() == L[n] else float(X0[n, mask].sum()),
                                                       difficulty, mask)
    person_extreme = p_ext | ~use_p
    if person_extreme.any() and use_p.sum() >= 2:
        warnings.append("extreme_persons_adjusted")

    # moslik (fit) va savol statistikasi
    th_f = np.where(np.isnan(theta), 0.0, theta)
    b_f = np.where(have_b, difficulty, 0.0)
    P = _prob(th_f, b_f)
    V = P * (1 - P)
    Z2 = np.where(obs & have_b[None, :], (X0 - P) ** 2 / np.maximum(V, EPS), np.nan)
    Wm = np.where(obs & have_b[None, :], V, 0.0)
    R2 = np.where(obs & have_b[None, :], (X0 - P) ** 2, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"), warnings_mod.catch_warnings():
        warnings_mod.simplefilter("ignore", RuntimeWarning)
        person_outfit = np.nanmean(Z2, axis=1)
        person_infit = R2.sum(axis=1) / np.where(Wm.sum(axis=1) > 0, Wm.sum(axis=1), np.nan)
        item_outfit = np.nanmean(np.where(np.isnan(theta)[:, None], np.nan, Z2), axis=0)
        item_infit = R2.sum(axis=0) / np.where(Wm.sum(axis=0) > 0, Wm.sum(axis=0), np.nan)
    item_n = obs.sum(axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        item_p = np.where(item_n > 0, X0.sum(axis=0) / np.where(item_n > 0, item_n, 1), np.nan)

    reliability = None
    good = ~person_extreme & ~np.isnan(theta)
    if good.sum() >= 3:
        var = float(np.var(theta[good], ddof=1))
        mse = float(np.mean(theta_se[good] ** 2))
        if var > mse > 0:
            reliability = round(1 - mse / var, 4)
    if int(use_p.sum()) < MIN_PERSONS_WARN:
        warnings.append(f"few_persons:{int(use_p.sum())}")

    return RaschResult(
        difficulty=difficulty, difficulty_se=difficulty_se, theta=theta, theta_se=theta_se,
        raw_score=r.astype(int), n_answered=L.astype(int), person_extreme=person_extreme, item_extreme=item_ext,
        item_p=item_p, item_n=item_n.astype(int), person_infit=person_infit, person_outfit=person_outfit,
        item_infit=item_infit, item_outfit=item_outfit, converged=converged, iterations=iters,
        reliability=reliability, warnings=warnings,
    )


def scale_scores(theta: np.ndarray, reference: np.ndarray | None = None, *, center: float = 50.0, spread: float = 10.0,
                 lo: float = 0.0, hi: float = 75.0) -> np.ndarray:
    """Standart (T) ball: center + spread * z, [lo, hi] ga qirqiladi. z — `reference` (odatda ekstremal bo'lmagan
    o'quvchilar thetasi) o'rtacha/standart og'ishiga nisbatan. Std = 0 bo'lsa hamma = center."""
    ref = theta if reference is None else reference
    ref = ref[~np.isnan(ref)]
    out = np.full(theta.shape, np.nan)
    if ref.size == 0:
        return out
    sd = float(np.std(ref, ddof=1)) if ref.size > 1 else 0.0
    mu = float(np.mean(ref))
    ok = ~np.isnan(theta)
    out[ok] = center if sd < 1e-9 else np.clip(center + spread * (theta[ok] - mu) / sd, lo, hi)
    return np.round(out, 1)   # rasmiy shkala bir xonali kasr bilan
