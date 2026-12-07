import logging
import math
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from ..config import settings
from ..db import SessionLocal
from ..models import IngestRun, Price, RawPayload
from .base import PriceRecord, PriceSource
from .pihps import PihpsSource
from .synthetic import SyntheticSource

log = logging.getLogger("ingest")


def today_local() -> date:
    return datetime.now(ZoneInfo(settings.timezone)).date()


def get_source(name: str | None = None) -> PriceSource:
    name = name or settings.price_source
    if name == "synthetic":
        return SyntheticSource()
    if name == "pihps":
        return PihpsSource()
    raise ValueError(f"Sumber tidak dikenal: {name}")


def clean(records: list[PriceRecord]) -> tuple[list[PriceRecord], int]:
    """Pembersihan minimal: buang harga tak valid & duplikat. Deteksi outlier ditunda ke Fase 2
    (outlier ditandai, bukan dihapus, supaya data bersih tetap bisa ditelusuri ke data mentah)."""
    seen: dict[tuple, PriceRecord] = {}
    for r in records:
        if r.price is None or not math.isfinite(r.price) or r.price <= 0:
            continue
        seen[(r.date, r.commodity, r.province)] = r
    kept = list(seen.values())
    return kept, len(records) - len(kept)


def upsert(session, source: str, records: list[PriceRecord]) -> int:
    now = datetime.now(timezone.utc)
    rows = [
        dict(date=r.date, commodity=r.commodity, province=r.province, price=r.price, source=source, ingested_at=now)
        for r in records
    ]
    for i in range(0, len(rows), 5000):
        stmt = insert(Price).values(rows[i : i + 5000])
        stmt = stmt.on_conflict_do_update(
            constraint="uq_price", set_={"price": stmt.excluded.price, "ingested_at": stmt.excluded.ingested_at}
        )
        session.execute(stmt)
    return len(rows)


def run_ingest(start: date, end: date, source_name: str | None = None) -> int:
    source = get_source(source_name)
    with SessionLocal() as session:
        run = IngestRun(source=source.name, start_date=start, end_date=end)
        session.add(run)
        session.commit()
        run_id = run.id
        saved = 0
        try:
            records, raws = source.fetch(start, end)
            for raw in raws:
                session.add(RawPayload(source=source.name, params=raw["params"], payload=raw["payload"]))
            kept, dropped = clean(records)
            saved = upsert(session, source.name, kept)
            status, n_fetched, n_dropped, msg = "ok", len(records), dropped, None
        except Exception as e:  # noqa: BLE001
            log.exception("Ingest gagal")
            session.rollback()
            status, n_fetched, n_dropped, msg = "error", 0, 0, str(e)[:1000]
        run = session.get(IngestRun, run_id)
        run.status, run.n_fetched, run.n_saved, run.n_dropped, run.message = status, n_fetched, saved, n_dropped, msg
        run.finished_at = datetime.now(timezone.utc)
        session.commit()
        return saved


def daily_job():
    end = today_local()
    run_ingest(end - timedelta(days=settings.daily_pull_days), end)


def backfill_if_needed():
    """Saat startup: isi riwayat jika kosong, atau tambal celah jika aplikasi sempat mati."""
    with SessionLocal() as session:
        last = session.scalar(select(func.max(Price.date)).where(Price.source == settings.price_source))
    end = today_local()
    start = end - timedelta(days=settings.backfill_days) if last is None else last - timedelta(days=settings.daily_pull_days)
    if last is None or last < end:
        log.info("Backfill %s -> %s (%s)", start, end, settings.price_source)
        run_ingest(start, end)
