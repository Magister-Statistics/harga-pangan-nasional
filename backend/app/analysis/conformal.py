"""Fase 4: lapisan conformal di atas prediksi satu-langkah hasil backtest (Fase 3).

Semua perhitungan di skala LOG: skor nonkonformitas |log y - log ŷ| sehingga interval bersifat
multiplikatif ([ŷ·e^-q, ŷ·e^q]), selalu positif, dan lebarnya proporsional dengan level harga.

Metode:
  split    Split conformal klasik: kuantil dari n_cal sisaan pertama, DIPAKAI TETAP untuk seluruh data uji.
           Menganggap exchangeability -> inilah yang diduga melenceng pada data harga.
  rolling  Kalibrasi ulang tiap minggu memakai `window` sisaan terakhir (jendela geser).
  aci      Adaptive Conformal Inference (Gibbs & Candès, 2021): level α_t disesuaikan online dari
           hit/miss terakhir, α_{t+1} = α_t + γ(α − miss_t), di atas basis kalibrasi jendela geser.
  cqr      Conformalized Quantile Regression (Romano et al., 2019): kuantil LightGBM 5%/95% lalu
           dikoreksi dengan kuantil skor max(lo − y, y − hi) dari n_cal baris pertama.

Catatan: ini BUKAN EnbPI penuh (tanpa ensemble bootstrap); 'rolling' mengambil ide sliding-residual-nya.
Bila k = ceil((n+1)(1-α_t)) > n, kuantil dibatasi di skor maksimum (bukan tak hingga) agar interval tetap
berhingga; ini sedikit lebih agresif daripada definisi murni.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats
from scipy.special import xlogy

METHODS = {
    "split": "Split conformal (statis)",
    "rolling": "Conformal jendela geser",
    "aci": "ACI (adaptif)",
    "cqr": "CQR (kuantil LightGBM)",
}


def kth_quantile(scores: np.ndarray, alpha: float) -> float:
    """Kuantil conformal: skor terkecil ke-k, k = ceil((n+1)(1-α)). k>n -> maks; k<1 -> 0."""
    n = len(scores)
    if n == 0:
        return float("inf")
    k = math.ceil((n + 1) * (1 - alpha))
    if k > n:
        return float(np.max(scores))
    if k < 1:
        return 0.0
    return float(np.sort(scores)[k - 1])


def conformal_intervals(y, yhat, lo_q, hi_q, alpha, n_cal, window, gamma, nxt=None):
    """Semua input skala log. y,yhat,lo_q,hi_q: array panjang N (lo_q/hi_q boleh None).
    nxt: dict(yhat, lo_q, hi_q) untuk minggu depan. Kembalikan dict metode -> interval pada baris n_cal..N-1."""
    N = len(y)
    s = np.abs(y - yhat)
    ev = range(n_cal, N)
    out: dict = {}

    q = kth_quantile(s[:n_cal], alpha)
    out["split"] = {"lo": yhat[n_cal:] - q, "hi": yhat[n_cal:] + q,
                    "next": None if nxt is None else (nxt["yhat"] - q, nxt["yhat"] + q)}

    qs = np.array([kth_quantile(s[max(0, i - window):i], alpha) for i in ev])
    out["rolling"] = {"lo": yhat[n_cal:] - qs, "hi": yhat[n_cal:] + qs,
                      "next": None if nxt is None else
                      (lambda qn: (nxt["yhat"] - qn, nxt["yhat"] + qn))(kth_quantile(s[-window:], alpha))}

    a, lo, hi, al = alpha, [], [], []
    for i in ev:
        qi = kth_quantile(s[max(0, i - window):i], a)
        l, h = yhat[i] - qi, yhat[i] + qi
        lo.append(l); hi.append(h); al.append(a)
        miss = 0.0 if (l <= y[i] <= h) else 1.0
        a += gamma * (alpha - miss)
    qn = kth_quantile(s[-window:], a)
    out["aci"] = {"lo": np.array(lo), "hi": np.array(hi), "alpha_t": np.array(al), "alpha_next": a,
                  "next": None if nxt is None else (nxt["yhat"] - qn, nxt["yhat"] + qn)}

    if lo_q is not None and hi_q is not None:
        sc = np.maximum(lo_q - y, y - hi_q)
        n = n_cal
        k = math.ceil((n + 1) * (1 - alpha))
        qc = float(np.max(sc[:n])) if k > n else float(np.sort(sc[:n])[max(k, 1) - 1])
        l, h = lo_q[n_cal:] - qc, hi_q[n_cal:] + qc
        mid = (l + h) / 2
        cross = l > h
        l, h = np.where(cross, mid, l), np.where(cross, mid, h)
        nx = None
        if nxt is not None and nxt.get("lo_q") is not None:
            ln, hn = nxt["lo_q"] - qc, nxt["hi_q"] + qc
            nx = (ln, hn) if ln <= hn else ((ln + hn) / 2,) * 2
        out["cqr"] = {"lo": l, "hi": h, "next": nx}
    return out


def _lr_uc(x: int, N: int, p: float) -> float:
    ll0 = xlogy(N - x, 1 - p) + xlogy(x, p)
    ph = x / N
    ll1 = xlogy(N - x, 1 - ph) + xlogy(x, ph)
    return float(max(0.0, -2 * (ll0 - ll1)))


def _lr_ind(hit: np.ndarray) -> float:
    h = hit.astype(int)
    n00 = int(((h[:-1] == 0) & (h[1:] == 0)).sum()); n01 = int(((h[:-1] == 0) & (h[1:] == 1)).sum())
    n10 = int(((h[:-1] == 1) & (h[1:] == 0)).sum()); n11 = int(((h[:-1] == 1) & (h[1:] == 1)).sum())
    tot = n00 + n01 + n10 + n11
    if tot == 0 or (n01 + n11) == 0:
        return 0.0
    pi = (n01 + n11) / tot
    pi01 = n01 / (n00 + n01) if (n00 + n01) else 0.0
    pi11 = n11 / (n10 + n11) if (n10 + n11) else 0.0
    ll0 = xlogy(n00 + n10, 1 - pi) + xlogy(n01 + n11, pi)
    ll1 = xlogy(n00, 1 - pi01) + xlogy(n01, pi01) + xlogy(n10, 1 - pi11) + xlogy(n11, pi11)
    return float(max(0.0, -2 * (ll0 - ll1)))


def interval_metrics(y, lo, hi, alpha, regime=None, roll=13) -> dict:
    """y, lo, hi dalam rupiah. regime: array bool (True = periode Lebaran)."""
    N = len(y)
    cover = (y >= lo) & (y <= hi)
    x = int(N - cover.sum())
    width = hi - lo
    wink = width + (2 / alpha) * np.maximum(lo - y, 0) + (2 / alpha) * np.maximum(y - hi, 0)
    lr_uc = _lr_uc(x, N, alpha)
    lr_ind = _lr_ind(~cover)
    m = {
        "n": N, "misses": x, "picp": float(cover.mean()), "target": 1 - alpha,
        "mpiw": float(width.mean()), "rel_width": float((width / y).mean() * 100), "winkler": float(wink.mean()),
        "kupiec_p": float(stats.chi2.sf(lr_uc, 1)),
        "ind_p": float(stats.chi2.sf(lr_ind, 1)),
        "cc_p": float(stats.chi2.sf(lr_uc + lr_ind, 2)),
        "cov_leb": None, "cov_norm": None, "n_leb": 0,
    }
    if regime is not None:
        m["n_leb"] = int(regime.sum())
        if regime.sum() >= 4:
            m["cov_leb"] = float(cover[regime].mean())
        if (~regime).sum() >= 4:
            m["cov_norm"] = float(cover[~regime].mean())
    m["_cover"] = cover
    m["_roll"] = pd.Series(cover.astype(float)).rolling(roll, min_periods=roll).mean().values
    return m