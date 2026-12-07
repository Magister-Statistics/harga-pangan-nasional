"""Job backtest di background + simpan/baca hasil dari database."""
import logging
import threading
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import delete, select

from ..catalog import COMMODITIES
from ..config import settings
from ..db import SessionLocal
from ..models import Forecast, ForecastRun, Price
from .forecast import MODEL_LABEL, MODELS, backtest, evaluate, weekly_series

log = logging.getLogger("forecast")
STALE_AFTER = timedelta(minutes=30)


def _series(session, src, commodity, province):
    rows = session.execute(
        select(Price.date, Price.price)
        .where(Price.source == src, Price.commodity == commodity, Price.province == province)
        .order_by(Price.date)
    ).all()
    return weekly_series([r[0] for r in rows], [r[1] for r in rows])


def _save(session, run_id, src, commodity, province, bt):
    session.execute(delete(Forecast).where(
        Forecast.source == src, Forecast.commodity == commodity, Forecast.province == province, Forecast.freq == "W"))
    rows = []
    for m, pred in bt["preds"].items():
        for d, yt, yp in zip(bt["dates"], bt["y_true"], pred):
            rows.append(Forecast(
                run_id=run_id, source=src, commodity=commodity, province=province, freq="W", model=m,
                target_date=d, y_true=None if np.isnan(yt) else float(yt), y_pred=float(yp)))
    session.add_all(rows)


def _worker(run_id: int, src: str, province: str, commodities: list[str], test_weeks: int, refit_every: int):
    errors = []
    for i, c in enumerate(commodities, 1):
        with SessionLocal() as session:
            run = session.get(ForecastRun, run_id)
            run.message = f"{i}/{len(commodities)}: {c}"
            session.commit()
            try:
                bt = backtest(_series(session, src, c, province), test_weeks, refit_every)
                _save(session, run_id, src, c, province, bt)
                session.commit()
            except Exception as e:  # noqa: BLE001
                log.exception("Backtest gagal: %s", c)
                session.rollback()
                errors.append(f"{c}: {e}")
    with SessionLocal() as session:
        run = session.get(ForecastRun, run_id)
        run.status = "error" if errors else "ok"
        run.message = "; ".join(errors)[:1000] if errors else f"selesai ({len(commodities)} komoditas)"
        run.finished_at = datetime.now(timezone.utc)
        session.commit()


def start_run(commodity: str, province: str, test_weeks: int, refit_every: int, background: bool = True) -> int:
    commodities = list(COMMODITIES) if commodity == "all" else [commodity]
    if any(c not in COMMODITIES for c in commodities):
        raise ValueError("Komoditas tidak dikenal")
    src = settings.price_source
    with SessionLocal() as session:
        busy = session.scalar(select(ForecastRun).where(
            ForecastRun.status == "running", ForecastRun.started_at > datetime.now(timezone.utc) - STALE_AFTER))
        if busy:
            raise RuntimeError("Masih ada backtest yang berjalan. Tunggu sampai selesai.")
        run = ForecastRun(source=src, province=province, commodities=",".join(commodities),
                          params={"test_weeks": test_weeks, "refit_every": refit_every, "freq": "W"})
        session.add(run)
        session.commit()
        run_id = run.id
    args = (run_id, src, province, commodities, test_weeks, refit_every)
    if background:
        threading.Thread(target=_worker, args=args, daemon=True).start()
    else:
        _worker(*args)
    return run_id


def list_runs(session, limit=5):
    runs = session.scalars(select(ForecastRun).order_by(ForecastRun.id.desc()).limit(limit)).all()
    return [{
        "id": r.id, "province": r.province, "commodities": r.commodities.split(","), "status": r.status,
        "message": r.message, "params": r.params, "started_at": r.started_at.isoformat(),
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
    } for r in runs]


def load_results(session, commodity: str, province: str, src: str | None = None) -> dict:
    src = src or settings.price_source
    rows = session.execute(
        select(Forecast.model, Forecast.target_date, Forecast.y_true, Forecast.y_pred, Forecast.run_id)
        .where(Forecast.source == src, Forecast.commodity == commodity, Forecast.province == province,
               Forecast.freq == "W").order_by(Forecast.target_date)
    ).all()
    if not rows:
        return {"has_data": False, "commodity": commodity, "province": province, "source": src}

    by_date: dict = {}
    nxt: dict = {}
    for m, d, yt, yp, _ in rows:
        if yt is None:
            nxt.setdefault("date", d.isoformat())
            nxt.setdefault("preds", {})[m] = round(yp)
        else:
            by_date.setdefault(d, {"date": d.isoformat(), "actual": yt})[m] = round(yp)
    table = [by_date[d] for d in sorted(by_date)]

    s = _series(session, src, commodity, province)
    first = table[0]["date"]
    train = s[s.index < first]
    scale = float(np.mean(np.abs(np.diff(train.values)))) if len(train) > 2 else 0.0
    y_true = np.array([r["actual"] for r in table])
    preds = {m: np.array([r[m] for r in table], dtype=float) for m in MODELS if m in table[0]}
    metrics = evaluate(y_true, preds, scale)
    best = min(metrics, key=lambda x: x["rmse"])["model"]

    run = session.get(ForecastRun, max(r[4] for r in rows))
    return {
        "has_data": True, "commodity": commodity, "province": province, "source": src,
        "models": [{"key": m, "label": MODEL_LABEL[m]} for m in preds],
        "rows": table, "next": nxt, "metrics": metrics, "best_rmse": best, "n_test": len(table),
        "params": run.params if run else None,
        "run_at": run.finished_at.isoformat() if run and run.finished_at else None,
    }