"""EDA & diagnosis asumsi (Fase 2).

Tujuan: menyediakan bukti empiris bahwa data harga pangan MELANGGAR exchangeability
(non-stasioner, autokorelasi, volatilitas mengumpul, distribusi bergeser) -> alasan
mengapa conformal standar tidak otomatis valid dan metode adaptif diperlukan.
"""
from __future__ import annotations

import math
import warnings

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.seasonal import STL
from statsmodels.tsa.stattools import acf, adfuller, kpss, pacf

PERIOD = {"W": 52, "D": 365}
ROLL = {"W": 8, "D": 30}
ALPHA = 0.05


def _f(x, nd=4):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, nd) if math.isfinite(x) else None


def _prep(dates, prices, freq: str) -> pd.Series:
    s = pd.Series(prices, index=pd.to_datetime(dates), dtype=float).sort_index()
    s = s[~s.index.duplicated()]
    s = s[s > 0]
    if freq == "W":
        s = s.resample("W").mean().dropna()
    else:
        s = s.asfreq("D").interpolate(limit=7).dropna()
    return s


def _binseg(x: np.ndarray, n_bkps: int, min_size: int) -> list[int]:
    """Binary segmentation untuk pergeseran rata-rata (kriteria SSE)."""
    segs = [(0, len(x))]
    bkps: list[int] = []
    for _ in range(n_bkps):
        best = None
        for a, b in segs:
            n = b - a
            if n < 2 * min_size:
                continue
            seg = x[a:b]
            cs, cs2 = np.cumsum(seg), np.cumsum(seg**2)
            ks = np.arange(min_size, n - min_size + 1)
            left = cs2[ks - 1] - cs[ks - 1] ** 2 / ks
            rn = n - ks
            right = (cs2[-1] - cs2[ks - 1]) - (cs[-1] - cs[ks - 1]) ** 2 / rn
            tot = left + right
            i = int(np.argmin(tot))
            gain = (cs2[-1] - cs[-1] ** 2 / n) - tot[i]
            if best is None or gain > best[0]:
                best = (gain, a, b, a + int(ks[i]))
        if best is None:
            break
        _, a, b, k = best
        segs.remove((a, b))
        segs += [(a, k), (k, b)]
        bkps.append(k)
    return sorted(bkps)


def _test(name, stat, p, reject, h0, reading):
    return {"name": name, "stat": _f(stat), "p": _f(p, 5), "reject": bool(reject), "h0": h0, "reading": reading}


def compute_eda(dates, prices, freq: str = "W", n_bkps: int = 4) -> dict:
    freq = "D" if freq == "D" else "W"
    s = _prep(dates, prices, freq)
    n = len(s)
    if n < 60:
        raise ValueError(f"Data terlalu sedikit untuk analisis ({n} titik, minimal 60).")

    y = np.log(s.values)
    r = np.diff(y)
    idx = s.index
    period = PERIOD[freq]

    # ---- STL pada log harga
    stl_ok = n >= 2 * period + 2
    if stl_ok:
        res = STL(pd.Series(y, index=idx), period=period, robust=True).fit()
        trend, seas, resid = res.trend.values, res.seasonal.values, res.resid.values
        deseason = y - seas
    else:
        trend = seas = resid = None
        deseason = y

    # ---- change point (pergeseran rata-rata pada seri tanpa musiman)
    bkps = _binseg(deseason, max(0, min(n_bkps, 10)), min_size=max(8, n // 15)) if n_bkps > 0 else []
    edges = [0] + bkps + [n]
    changepoints = []
    for i, k in enumerate(bkps):
        before = float(np.exp(deseason[edges[i]:k].mean()))
        after = float(np.exp(deseason[k:edges[i + 2]].mean()))
        changepoints.append({
            "date": idx[k].date().isoformat(),
            "mean_before": _f(before, 0), "mean_after": _f(after, 0),
            "shift_pct": _f((after / before - 1) * 100, 2),
        })

    series = []
    for i in range(n):
        row = {"date": idx[i].date().isoformat(), "price": _f(s.values[i], 0), "deseason": _f(math.exp(deseason[i]), 0)}
        if stl_ok:
            row.update(trend=_f(math.exp(trend[i]), 0), seasonal=_f((math.exp(seas[i]) - 1) * 100, 3),
                       resid=_f((math.exp(resid[i]) - 1) * 100, 3))
        series.append(row)

    # ---- rolling
    w = ROLL[freq]
    rm = pd.Series(s.values, index=idx).rolling(w).mean()
    rs = pd.Series(np.r_[np.nan, r], index=idx).rolling(w).std()
    rolling = [{"date": idx[i].date().isoformat(), "mean": _f(rm.iloc[i], 0), "vol": _f(rs.iloc[i] * 100, 3)}
               for i in range(n) if not math.isnan(rm.iloc[i]) and not math.isnan(rs.iloc[i])]

    # ---- ACF / PACF
    nl = max(5, min(40, n // 4))
    bound = 1.96 / math.sqrt(len(r))
    a1 = acf(r, nlags=nl, fft=True)
    a2 = acf(r**2, nlags=nl, fft=True)
    pc = pacf(r, nlags=nl, method="ywm")
    acf_out = {
        "bound": _f(bound),
        "acf": [{"lag": k, "v": _f(a1[k])} for k in range(1, nl + 1)],
        "pacf": [{"lag": k, "v": _f(pc[k])} for k in range(1, nl + 1)],
        "acf_sq": [{"lag": k, "v": _f(a2[k])} for k in range(1, nl + 1)],
    }

    # ---- uji statistik
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        adf_l = adfuller(y, regression="c", autolag="AIC")
        adf_r = adfuller(r, regression="c", autolag="AIC")
        kp_l = kpss(y, regression="c", nlags="auto")
        lb_r = acorr_ljungbox(r, lags=[10], return_df=True).iloc[0]
        lb_r2 = acorr_ljungbox(r**2, lags=[10], return_df=True).iloc[0]
    half = len(r) // 2
    ks = stats.ks_2samp(r[:half], r[half:])
    lev = stats.levene(r[:half], r[half:])
    rho, p_rho = stats.spearmanr(np.arange(n), s.values)
    jb = stats.jarque_bera(r)

    tests = [
        _test("ADF — log harga", adf_l[0], adf_l[1], adf_l[1] < ALPHA, "ada unit root (non-stasioner)",
              "stasioner" if adf_l[1] < ALPHA else "tidak ada bukti stasioner (unit root tak ditolak)"),
        _test("KPSS — log harga", kp_l[0], kp_l[1], kp_l[1] < ALPHA, "stasioner di sekitar level konstan",
              "non-stasioner (stasioneritas ditolak)" if kp_l[1] < ALPHA else "stasioneritas tak ditolak"),
        _test("ADF — return", adf_r[0], adf_r[1], adf_r[1] < ALPHA, "ada unit root",
              "return stasioner" if adf_r[1] < ALPHA else "return pun belum stasioner"),
        _test("Ljung-Box (lag 10) — return", lb_r["lb_stat"], lb_r["lb_pvalue"], lb_r["lb_pvalue"] < ALPHA,
              "tidak ada autokorelasi",
              "ada autokorelasi → pengamatan tidak independen" if lb_r["lb_pvalue"] < ALPHA else "tidak ada autokorelasi signifikan"),
        _test("Ljung-Box (lag 10) — return²", lb_r2["lb_stat"], lb_r2["lb_pvalue"], lb_r2["lb_pvalue"] < ALPHA,
              "tidak ada efek ARCH",
              "volatilitas mengumpul (efek ARCH)" if lb_r2["lb_pvalue"] < ALPHA else "tidak ada efek ARCH signifikan"),
        _test("KS dua-sampel — paruh 1 vs 2", ks.statistic, ks.pvalue, ks.pvalue < ALPHA,
              "distribusi return sama di kedua paruh",
              "distribusi bergeser antar waktu" if ks.pvalue < ALPHA else "tidak ada pergeseran distribusi signifikan"),
        _test("Levene — varians paruh 1 vs 2", lev.statistic, lev.pvalue, lev.pvalue < ALPHA,
              "varians return sama di kedua paruh",
              "varians berubah antar waktu" if lev.pvalue < ALPHA else "varians relatif stabil"),
        _test("Spearman — tren harga vs waktu", rho, p_rho, p_rho < ALPHA, "tidak ada tren monoton",
              f"ada tren monoton (ρ={rho:.2f})" if p_rho < ALPHA else "tidak ada tren monoton signifikan"),
        _test("Jarque-Bera — return", jb.statistic, jb.pvalue, jb.pvalue < ALPHA, "return berdistribusi normal",
              "ekor tebal / tidak normal" if jb.pvalue < ALPHA else "tidak menyimpang dari normal"),
    ]

    flags = [
        {"key": "nonstationary", "label": "Non-stasioner (tren/level berubah)",
         "hit": bool(adf_l[1] >= ALPHA or kp_l[1] < ALPHA or p_rho < ALPHA)},
        {"key": "autocorr", "label": "Ada autokorelasi (tidak independen)", "hit": bool(lb_r["lb_pvalue"] < ALPHA)},
        {"key": "arch", "label": "Volatilitas mengumpul (heteroskedastis)", "hit": bool(lb_r2["lb_pvalue"] < ALPHA)},
        {"key": "shift", "label": "Distribusi bergeser antar waktu",
         "hit": bool(ks.pvalue < ALPHA or lev.pvalue < ALPHA)},
    ]

    hist_counts, hist_edges = np.histogram(r, bins=30)
    sd = float(np.std(r, ddof=1))
    return {
        "freq": freq, "n": n, "period": period, "stl_ok": stl_ok,
        "start": idx[0].date().isoformat(), "end": idx[-1].date().isoformat(),
        "summary": {
            "mean_price": _f(s.mean(), 0), "min_price": _f(s.min(), 0), "max_price": _f(s.max(), 0),
            "ret_sd_pct": _f(sd * 100, 3), "skew": _f(stats.skew(r)), "kurtosis_excess": _f(stats.kurtosis(r)),
        },
        "series": series, "rolling": rolling, "acf": acf_out, "changepoints": changepoints,
        "hist": [{"x": _f((hist_edges[i] + hist_edges[i + 1]) / 2 * 100, 3), "count": int(c)} for i, c in enumerate(hist_counts)],
        "tests": tests, "flags": flags,
    }