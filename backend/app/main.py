import logging
import threading
from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from . import scheduler
from .catalog import COMMODITIES, PROVINCES
from .config import settings
from .db import Base, engine, get_session
from .ingest.service import backfill_if_needed, run_ingest, today_local
from .models import IngestRun, Price
from .sources import SOURCES, pipeline_info
from .analysis.eda import compute_eda
from .analysis import forecast_service
from .analysis import conformal_service, forecast_service

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    scheduler.start()
    threading.Thread(target=backfill_if_needed, daemon=True).start()  # tidak memblokir startup
    yield
    scheduler.shutdown()


app = FastAPI(title="Pantau Harga Pangan", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"ok": True, "source": settings.price_source}


@app.get("/api/meta")
def meta():
    return {
        "source": settings.price_source,
        "source_label": SOURCES[settings.price_source]["label"],
        "provinces": PROVINCES,
        "commodities": [{"key": k, "label": v[0], "unit": v[1]} for k, v in COMMODITIES.items()],
    }


@app.get("/api/prices")
def prices(
    commodity: str,
    province: str = "Nasional",
    start: date | None = None,
    end: date | None = None,
    source: str | None = None,
    session=Depends(get_session),
):
    if commodity not in COMMODITIES:
        raise HTTPException(404, "Komoditas tidak dikenal")
    src = source or settings.price_source
    q = select(Price.date, Price.price).where(
        Price.source == src, Price.commodity == commodity, Price.province == province
    )
    if start:
        q = q.where(Price.date >= start)
    if end:
        q = q.where(Price.date <= end)
    rows = session.execute(q.order_by(Price.date)).all()
    return {
        "commodity": commodity, "province": province, "source": src,
        "data": [{"date": d.isoformat(), "price": p} for d, p in rows],
    }


@app.get("/api/latest")
def latest(province: str = "Nasional", source: str | None = None, session=Depends(get_session)):
    src = source or settings.price_source
    max_d = session.scalar(
        select(func.max(Price.date)).where(Price.source == src, Price.province == province)
    )
    if max_d is None:
        return {"as_of": None, "items": []}
    rows = session.execute(
        select(Price.commodity, Price.date, Price.price)
        .where(Price.source == src, Price.province == province, Price.date >= max_d - timedelta(days=10))
        .order_by(Price.commodity, Price.date)
    ).all()
    by_c: dict[str, list[tuple[date, float]]] = {}
    for c, d, p in rows:
        by_c.setdefault(c, []).append((d, p))

    def pct(a, b):
        return None if not b else round((a - b) / b * 100, 2)

    items = []
    for c, series in by_c.items():
        d_last, p_last = series[-1]
        prev = series[-2][1] if len(series) > 1 else None
        wk = next((p for d, p in reversed(series) if d <= d_last - timedelta(days=7)), None)
        label, unit = COMMODITIES[c]
        items.append({
            "commodity": c, "label": label, "unit": unit, "date": d_last.isoformat(),
            "price": p_last, "change_1d_pct": pct(p_last, prev), "change_7d_pct": pct(p_last, wk),
        })
    return {"as_of": max_d.isoformat(), "items": items}


@app.get("/api/ingest/status")
def ingest_status(session=Depends(get_session)):
    src = settings.price_source
    n, d0, d1 = session.execute(
        select(func.count(), func.min(Price.date), func.max(Price.date)).where(Price.source == src)
    ).one()
    runs = session.scalars(select(IngestRun).order_by(IngestRun.id.desc()).limit(10)).all()
    return {
        "source": src, "rows": n,
        "first_date": d0.isoformat() if d0 else None, "last_date": d1.isoformat() if d1 else None,
        "runs": [
            {
                "id": r.id, "source": r.source, "status": r.status,
                "started_at": r.started_at.isoformat(),
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                "n_fetched": r.n_fetched, "n_saved": r.n_saved, "n_dropped": r.n_dropped, "message": r.message,
            }
            for r in runs
        ],
    }


@app.post("/api/ingest/run")
def ingest_run(days: int = 7):
    end = today_local()
    saved = run_ingest(end - timedelta(days=days), end)
    return {"saved": saved}

@app.get("/api/sources")
def sources(session=Depends(get_session)):
    last_ok = session.scalar(
        select(IngestRun).where(IngestRun.status == "ok", IngestRun.source == settings.price_source)
        .order_by(IngestRun.id.desc()).limit(1)
    )
    last_err = session.scalar(
        select(IngestRun).where(IngestRun.status == "error").order_by(IngestRun.id.desc()).limit(1)
    )
    return {
        "active": settings.price_source,
        "sources": [{"key": k, **v} for k, v in SOURCES.items()],
        "pipeline": {
            **pipeline_info(),
            "next_run": scheduler.next_run(),
            "last_ok": last_ok.finished_at.isoformat() if last_ok and last_ok.finished_at else None,
            "last_error": {"at": last_err.started_at.isoformat(), "message": last_err.message} if last_err else None,
        },
    }


@app.get("/api/eda")
def eda(
    commodity: str,
    province: str = "Nasional",
    freq: str = "W",
    n_bkps: int = 4,
    source: str | None = None,
    session=Depends(get_session),
):
    if commodity not in COMMODITIES:
        raise HTTPException(404, "Komoditas tidak dikenal")
    src = source or settings.price_source
    rows = session.execute(
        select(Price.date, Price.price)
        .where(Price.source == src, Price.commodity == commodity, Price.province == province)
        .order_by(Price.date)
    ).all()
    try:
        out = compute_eda([r[0] for r in rows], [r[1] for r in rows], freq, n_bkps)
    except ValueError as e:
        raise HTTPException(422, str(e))
    out.update(commodity=commodity, province=province, source=src)
    return out

@app.post("/api/forecast/run")
def forecast_run(commodity: str = "beras_medium", province: str = "Nasional",
                 test_weeks: int = 52, refit_every: int = 13):
    """commodity='all' menjalankan semua komoditas secara berurutan."""
    try:
        run_id = forecast_service.start_run(commodity, province, max(12, min(test_weeks, 156)), refit_every)
    except ValueError as e:
        raise HTTPException(404, str(e))
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return {"run_id": run_id}


@app.get("/api/forecast/runs")
def forecast_runs(session=Depends(get_session)):
    return forecast_service.list_runs(session)


@app.get("/api/forecast/results")
def forecast_results(commodity: str, province: str = "Nasional", session=Depends(get_session)):
    if commodity not in COMMODITIES:
        raise HTTPException(404, "Komoditas tidak dikenal")
    return forecast_service.load_results(session, commodity, province)

@app.get("/api/conformal")
def conformal(
    commodity: str,
    province: str = "Nasional",
    model: str = "arimax",
    alpha: float = 0.1,
    n_cal: int = 26,
    window: int = 52,
    gamma: float = 0.02,
    session=Depends(get_session),
):
    if commodity not in COMMODITIES:
        raise HTTPException(404, "Komoditas tidak dikenal")
    if not (0.01 <= alpha <= 0.5) or n_cal < 10 or window < 10 or not (0 < gamma <= 0.2):
        raise HTTPException(422, "Parameter tidak valid")
    try:
        return conformal_service.compute(session, commodity, province, model, alpha, n_cal, window, gamma)
    except ValueError as e:
        raise HTTPException(422, str(e))