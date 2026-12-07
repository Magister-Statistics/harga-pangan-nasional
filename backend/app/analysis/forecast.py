"""Fase 3: model dasar + backtest rolling-origin (one-step-ahead, expanding window).

Model:
  naive     : y[t] = y[t-1]
  snaive    : y[t] = y[t-52]                       (naive musiman)
  arimax    : ARIMA(1,1,1) + regressor Fourier(K=3) + efek Lebaran   (dynamic harmonic regression)
  lightgbm  : gradient boosting pada log-return dengan fitur lag/rolling/kalender

Semua prediksi dibuat di skala log lalu dikembalikan ke rupiah. Setiap prediksi hanya memakai data
sebelum tanggal target (tanpa kebocoran). Model dilatih ulang tiap `refit_every` minggu.
Sisaan (y_true - y_pred) dari backtest inilah bahan baku lapisan conformal di Fase 4.
"""
from __future__ import annotations

import math
import warnings
from datetime import date

import numpy as np
import pandas as pd
from scipy import stats

from .eda import _prep

MODELS = ["naive", "snaive", "arimax", "lightgbm"]
MODEL_LABEL = {
    "naive": "Naive",
    "snaive": "Naive musiman (52 mgg)",
    "arimax": "ARIMA(1,1,1) + Fourier + Lebaran",
    "lightgbm": "LightGBM (log-return)",
}
MIN_TRAIN = 104  # minggu

LEBARAN = [
    date(2018, 6, 15), date(2019, 6, 5), date(2020, 5, 24), date(2021, 5, 13), date(2022, 5, 2),
    date(2023, 4, 22), date(2024, 4, 10), date(2025, 3, 31), date(2026, 3, 20), date(2027, 3, 9),
    date(2028, 2, 26), date(2029, 2, 14), date(2030, 2, 4),
]


def weekly_series(dates, prices) -> pd.Series:
    return _prep(dates, prices, "W")


def calendar_features(idx: pd.DatetimeIndex) -> pd.DataFrame:
    ang = 2 * np.pi * idx.dayofyear.values / 365.25
    out = {}
    for k in (1, 2, 3):
        out[f"sin{k}"] = np.sin(k * ang)
        out[f"cos{k}"] = np.cos(k * ang)
    L = np.array(LEBARAN, dtype="datetime64[D]")
    d = idx.values.astype("datetime64[D]")
    wk = (L[None, :] - d[:, None]).astype(int) / 7.0  # minggu sampai tiap Lebaran (+ = sebelum)
    out["bump"] = np.exp(-0.5 * ((wk - 1.43) / 1.7) ** 2).sum(axis=1)  # puncak ~10 hari sebelum
    near = wk[np.arange(len(d)), np.abs(wk).argmin(axis=1)]
    out["wk_to"] = np.clip(near, -8, 8)
    return pd.DataFrame(out, index=idx)


def _arimax(y, X, targets, refit_every):
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    preds, res, known, fails = [], None, 0, 0
    for j, t in enumerate(targets):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                if res is None or j % refit_every == 0:
                    res = SARIMAX(y[:t], exog=X[:t], order=(1, 1, 1),
                                  enforce_stationarity=False, enforce_invertibility=False).fit(disp=False, maxiter=200)
                    known = t
                elif known < t:
                    res = res.extend(y[known:t], exog=X[known:t])
                    known = t
                p = float(res.forecast(steps=1, exog=X[t:t + 1])[0])
            if not math.isfinite(p):
                raise ValueError("prediksi tidak finite")
        except Exception:  # noqa: BLE001  -> fallback naive agar backtest tidak berhenti
            p, res, fails = float(y[t - 1]), None, fails + 1
        preds.append(p)
    return np.array(preds), fails


QUANTILES = (0.05, 0.95)


def _lgb_matrix(y_ext, all_idx, cal):
    ys = pd.Series(y_ext, index=all_idx)
    r = ys.diff()
    F = pd.DataFrame(index=all_idx)
    for k in (1, 2, 3, 4, 8, 13):
        F[f"r{k}"] = r.shift(k)
    y1 = ys.shift(1)
    F["dev13"] = y1 - y1.rolling(13).mean()
    F["dev26"] = y1 - y1.rolling(26).mean()
    F["vol4"] = r.shift(1).rolling(4).std()
    F["vol13"] = r.shift(1).rolling(13).std()
    for c in cal.columns:
        F[c] = cal[c].values
    return ys.values, F.values, r.values


def _lgb_params(**kw):
    return dict(
        n_estimators=250, learning_rate=0.03, num_leaves=7, min_child_samples=10,
        subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0,
        random_state=0, n_jobs=1, deterministic=True, force_row_wise=True, verbose=-1, **kw,
    )


def _train_rows(Fv, tgt, t):
    rows = np.arange(26, t)
    ok = np.isfinite(Fv[rows]).all(axis=1) & np.isfinite(tgt[rows])
    return rows[ok]


def _lightgbm(y_ext, all_idx, cal, targets, refit_every):
    import lightgbm as lgb

    yv, Fv, tgt = _lgb_matrix(y_ext, all_idx, cal)
    preds, model = [], None
    for j, t in enumerate(targets):
        if model is None or j % refit_every == 0:
            rows = _train_rows(Fv, tgt, t)
            model = lgb.LGBMRegressor(**_lgb_params()).fit(Fv[rows], tgt[rows])
        preds.append(float(yv[t - 1] + model.predict(Fv[t:t + 1])[0]))
    return np.array(preds)


QUANTILES = (0.05, 0.95)


def _lgb_matrix(y_ext, all_idx, cal):
    ys = pd.Series(y_ext, index=all_idx)
    r = ys.diff()
    F = pd.DataFrame(index=all_idx)
    for k in (1, 2, 3, 4, 8, 13):
        F[f"r{k}"] = r.shift(k)
    y1 = ys.shift(1)
    F["dev13"] = y1 - y1.rolling(13).mean()
    F["dev26"] = y1 - y1.rolling(26).mean()
    F["vol4"] = r.shift(1).rolling(4).std()
    F["vol13"] = r.shift(1).rolling(13).std()
    for c in cal.columns:
        F[c] = cal[c].values
    return ys.values, F.values, r.values


def _lgb_params(**kw):
    return dict(
        n_estimators=250, learning_rate=0.03, num_leaves=7, min_child_samples=10,
        subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0,
        random_state=0, n_jobs=1, deterministic=True, force_row_wise=True, verbose=-1, **kw,
    )


def _train_rows(Fv, tgt, t):
    rows = np.arange(26, t)
    ok = np.isfinite(Fv[rows]).all(axis=1) & np.isfinite(tgt[rows])
    return rows[ok]


def _lightgbm(y_ext, all_idx, cal, targets, refit_every):
    import lightgbm as lgb

    yv, Fv, tgt = _lgb_matrix(y_ext, all_idx, cal)
    preds, model = [], None
    for j, t in enumerate(targets):
        if model is None or j % refit_every == 0:
            rows = _train_rows(Fv, tgt, t)
            model = lgb.LGBMRegressor(**_lgb_params()).fit(Fv[rows], tgt[rows])
        preds.append(float(yv[t - 1] + model.predict(Fv[t:t + 1])[0]))
    return np.array(preds)


def _lightgbm_quantiles(y_ext, all_idx, cal, targets, refit_every, qs=QUANTILES):
    """Kuantil bawah/atas (default 5%/95%) untuk CQR. Prediksi di skala log."""
    import lightgbm as lgb

    yv, Fv, tgt = _lgb_matrix(y_ext, all_idx, cal)
    out = {q: [] for q in qs}
    models = None
    for j, t in enumerate(targets):
        if models is None or j % refit_every == 0:
            rows = _train_rows(Fv, tgt, t)
            models = {q: lgb.LGBMRegressor(**_lgb_params(objective="quantile", alpha=q)).fit(Fv[rows], tgt[rows])
                      for q in qs}
        for q in qs:
            out[q].append(float(yv[t - 1] + models[q].predict(Fv[t:t + 1])[0]))
    lo, hi = np.array(out[qs[0]]), np.array(out[qs[-1]])
    return np.minimum(lo, hi), np.maximum(lo, hi)

def backtest(s: pd.Series, test_weeks: int = 52, refit_every: int = 13) -> dict:
    """Kembalikan {'dates', 'y_true', 'preds': {model: array harga}, 'future_date', 'fails'}.
    Elemen terakhir dates/preds adalah prediksi minggu depan (y_true = NaN)."""
    n = len(s)
    test_weeks = min(int(test_weeks), n - MIN_TRAIN)
    if test_weeks < 12:
        raise ValueError(f"Data kurang: butuh ≥ {MIN_TRAIN + 12} minggu, tersedia {n}.")
    refit_every = max(1, int(refit_every))

    y = np.log(s.values)
    fut = s.index[-1] + pd.Timedelta(days=7)
    all_idx = s.index.append(pd.DatetimeIndex([fut]))
    y_ext = np.r_[y, np.nan]
    cal = calendar_features(all_idx)
    start = n - test_weeks
    targets = list(range(start, n + 1))

    preds_log = {
        "naive": np.array([y[t - 1] for t in targets]),
        "snaive": np.array([y[t - 52] for t in targets]),
    }
    X = cal[["sin1", "cos1", "sin2", "cos2", "sin3", "cos3", "bump"]].values
    preds_log["arimax"], fails = _arimax(y, X, targets, refit_every)
    preds_log["lightgbm"] = _lightgbm(y_ext, all_idx, cal, targets, refit_every)
    preds_log["lgbq_lo"], preds_log["lgbq_hi"] = _lightgbm_quantiles(y_ext, all_idx, cal, targets, refit_every)
    return {
        "dates": [all_idx[t].date() for t in targets],
        "y_true": np.r_[s.values[start:], np.nan],
        "preds": {m: np.exp(v) for m, v in preds_log.items()},
        "fails": fails,
        "test_weeks": test_weeks,
        "refit_every": refit_every,
    }


def dm_test(e_base: np.ndarray, e_model: np.ndarray) -> tuple[float, float] | None:
    """Diebold-Mariano (h=1, loss kuadrat, koreksi Harvey-Leybourne-Newbold, t(T-1)).
    Statistik > 0 berarti model lebih baik daripada baseline."""
    d = e_base**2 - e_model**2
    T = len(d)
    if T < 10 or np.std(d) < 1e-12:
        return None
    dm = d.mean() / math.sqrt(d.var(ddof=1) / T) * math.sqrt((T - 1) / T)
    return float(dm), float(2 * (1 - stats.t.cdf(abs(dm), T - 1)))


def evaluate(y_true: np.ndarray, preds: dict[str, np.ndarray], scale: float) -> list[dict]:
    """Metrik pada skala rupiah. MASE memakai skala naive in-sample (rata-rata |Δharga| di data latih)."""
    out = []
    e_naive = y_true - preds["naive"]
    for m in MODELS:
        if m not in preds:
            continue
        e = y_true - preds[m]
        row = {
            "model": m, "label": MODEL_LABEL[m],
            "mae": float(np.mean(np.abs(e))),
            "rmse": float(np.sqrt(np.mean(e**2))),
            "mape": float(np.mean(np.abs(e) / y_true) * 100),
            "mase": float(np.mean(np.abs(e)) / scale) if scale > 0 else None,
            "dm_stat": None, "dm_p": None,
        }
        if m != "naive":
            r = dm_test(e_naive, e)
            if r:
                row["dm_stat"], row["dm_p"] = r
        out.append(row)
    return out