from datetime import date, datetime, timezone

from sqlalchemy import JSON, Date, DateTime, Float, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def utcnow():
    return datetime.now(timezone.utc)


class Price(Base):
    """Data bersih. Satu baris = satu harga per (tanggal, komoditas, provinsi, sumber)."""

    __tablename__ = "prices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    commodity: Mapped[str] = mapped_column(String(64))
    province: Mapped[str] = mapped_column(String(64))
    price: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(32))
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint("date", "commodity", "province", "source", name="uq_price"),
        Index("ix_price_lookup", "source", "province", "commodity", "date"),
    )


class RawPayload(Base):
    """Respons mentah dari sumber eksternal, disimpan apa adanya untuk audit/reproduksibilitas."""

    __tablename__ = "raw_payloads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    params: Mapped[dict] = mapped_column(JSON)
    payload: Mapped[dict] = mapped_column(JSON)


class IngestRun(Base):
    __tablename__ = "ingest_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | ok | error
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    n_fetched: Mapped[int] = mapped_column(Integer, default=0)
    n_saved: Mapped[int] = mapped_column(Integer, default=0)
    n_dropped: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)

class ForecastRun(Base):
    """Satu job backtest (satu atau semua komoditas untuk satu wilayah)."""

    __tablename__ = "forecast_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    province: Mapped[str] = mapped_column(String(64))
    commodities: Mapped[str] = mapped_column(Text)  # dipisah koma
    params: Mapped[dict] = mapped_column(JSON)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | ok | error
    message: Mapped[str | None] = mapped_column(Text, nullable=True)


class Forecast(Base):
    """Prediksi satu-langkah hasil backtest. y_true NULL = prediksi minggu depan (belum ada aktual).
    Tabel ini adalah masukan Fase 4 (sisaan -> kalibrasi conformal)."""

    __tablename__ = "forecasts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32))
    commodity: Mapped[str] = mapped_column(String(64))
    province: Mapped[str] = mapped_column(String(64))
    freq: Mapped[str] = mapped_column(String(4), default="W")
    model: Mapped[str] = mapped_column(String(32))
    target_date: Mapped[date] = mapped_column(Date)
    y_true: Mapped[float | None] = mapped_column(Float, nullable=True)
    y_pred: Mapped[float] = mapped_column(Float)

    __table_args__ = (
        UniqueConstraint("source", "commodity", "province", "freq", "model", "target_date", name="uq_forecast"),
        Index("ix_forecast_lookup", "source", "province", "commodity", "freq"),
    )