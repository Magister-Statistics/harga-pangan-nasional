"""Menghitung interval conformal dari tabel `forecasts` (hasil backtest Fase 3)."""
import numpy as np
import pandas as pd
from sqlalchemy import select

from ..config import settings
from ..models import Forecast
from .conformal import METHODS, conformal_intervals, interval_metrics
from .forecast import MODEL_LABEL, calendar_features

POINT_MODELS = ["naive", "snaive", "arimax", "lightgbm"]
SHOW_METHODS = ["split", "rolling", "aci"]


def _r(x, nd=4):
    return None if x is None or (isinstance(x, float) and not np.isfinite(x)) else round(float(x), nd)


def compute(session, commodity, province, model="arimax", alpha=0.1, n_cal=26, window=52, gamma=0.02, src=None):
    src = src or settings.price_source
    rows = session.execute(
        select(Forecast.model, Forecast.target_date, Forecast.y_true, Forecast.y_pred)
        .where(Forecast.source == src, Forecast.commodity == commodity, Forecast.province == province,
               Forecast.freq == "W").order_by(Forecast.target_date)
    ).all()
    if not rows:
        return {"has_data": False}

    by: dict[str, dict] = {}
    nxt_date, truth = None, {}
    for m, d, yt, yp in rows:
        by.setdefault(m, {})[d] = yp
        if yt is None:
            nxt_date = d
        else:
            truth[d] = yt
    dates = sorted(truth)
    N = len(dates)
    if N - n_cal < 20:
        raise ValueError(f"Data uji terlalu pendek: {N} minggu, kalibrasi {n_cal}. Butuh ≥ {n_cal + 20} "
                         f"(jalankan ulang backtest dengan jendela uji lebih panjang, mis. 104 minggu).")
    if model not in POINT_MODELS or model not in by:
        raise ValueError("Model tidak tersedia")

    y_price = np.array([truth[d] for d in dates])
    y = np.log(y_price)
    ev_dates = dates[n_cal:]
    y_ev = y_price[n_cal:]
    bump = calendar_features(pd.DatetimeIndex(ev_dates))["bump"].values
    regime = bump > 0.3  # ≈ 5 minggu menjelang Lebaran
    has_q = "lgbq_lo" in by and "lgbq_hi" in by and nxt_date is not None

    def arr(key):
        return np.log(np.array([by[key][d] for d in dates]))

    def nx(key):
        return float(np.log(by[key][nxt_date])) if nxt_date else None

    def run(m):
        nxt = {"yhat": nx(m)} if nxt_date else None
        lo_q = hi_q = None
        if has_q and m == "lightgbm":
            lo_q, hi_q = arr("lgbq_lo"), arr("lgbq_hi")
            nxt.update(lo_q=nx("lgbq_lo"), hi_q=nx("lgbq_hi"))
        return conformal_intervals(y, arr(m), lo_q, hi_q, alpha, n_cal, window, gamma, nxt)

    grid, detail_res = [], None
    for m in POINT_MODELS:
        if m not in by:
            continue
        res = run(m)
        if m == model:
            detail_res = res
        for meth in METHODS:
            if meth not in res:
                continue
            iv = res[meth]
            met = interval_metrics(y_ev, np.exp(iv["lo"]), np.exp(iv["hi"]), alpha, regime)
            met.pop("_cover"); met.pop("_roll")
            grid.append({"model": m if meth != "cqr" else "lgbq",
                         "model_label": MODEL_LABEL[m] if meth != "cqr" else "LightGBM kuantil 5/95%",
                         "method": meth, "method_label": METHODS[meth],
                         **{k: _r(v, 5) if isinstance(v, float) else v for k, v in met.items()}})

    # ---- detail untuk model terpilih
    detail_rows = [{"date": ev_dates[i].isoformat(), "actual": round(y_ev[i]),
                    "point": round(float(np.exp(arr(model)[n_cal + i]))), "leb": bool(regime[i])}
                   for i in range(len(ev_dates))]
    roll_rows = [{"date": d.isoformat()} for d in ev_dates]
    nxt_out = {"date": nxt_date.isoformat() if nxt_date else None,
               "point": round(by[model][nxt_date]) if nxt_date else None, "intervals": {}}
    cqr_res = run("lightgbm") if has_q else None
    for meth in METHODS:
        src_res = cqr_res if meth == "cqr" else detail_res
        if not src_res or meth not in src_res:
            continue
        iv = src_res[meth]
        lo, hi = np.exp(iv["lo"]), np.exp(iv["hi"])
        met = interval_metrics(y_ev, lo, hi, alpha, regime)
        for i in range(len(ev_dates)):
            detail_rows[i][f"{meth}_lo"] = round(float(lo[i]))
            detail_rows[i][f"{meth}_hi"] = round(float(hi[i]))
            detail_rows[i][f"{meth}_miss"] = bool(not met["_cover"][i])
            roll_rows[i][meth] = _r(met["_roll"][i])
            if meth == "aci":
                detail_rows[i]["alpha_t"] = _r(iv["alpha_t"][i], 4)
        if iv.get("next"):
            nxt_out["intervals"][meth] = [round(float(np.exp(iv["next"][0]))), round(float(np.exp(iv["next"][1])))]
    return {
        "has_data": True, "commodity": commodity, "province": province, "source": src,
        "params": {"alpha": alpha, "n_cal": n_cal, "window": window, "gamma": gamma, "model": model,
                   "n_rows": N, "n_eval": len(ev_dates), "eval_start": ev_dates[0].isoformat(),
                   "n_leb": int(regime.sum()), "has_cqr": bool(has_q),
                   "alpha_next": _r(detail_res["aci"]["alpha_next"], 4)},
        "methods": [{"key": k, "label": v} for k, v in METHODS.items() if k != "cqr" or has_q],
        "grid": grid, "rows": detail_rows, "rolling": roll_rows, "next": nxt_out,
    }