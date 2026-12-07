from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://app:app@localhost:5432/pangan"
    price_source: str = "synthetic"  # synthetic | pihps
    backfill_days: int = 1095
    daily_pull_days: int = 7  # tarik ulang 7 hari terakhir tiap hari (menangkap revisi data)
    ingest_hour: int = 8
    timezone: str = "Asia/Jakarta"
    pihps_base_url: str = "https://www.bi.go.id/hargapangan/WebSite/TabelHarga/GetGridDataDaily"
    pihps_verified: bool = False  # set True setelah endpoint PIHPS diverifikasi
    cors_origins: str = "http://localhost:3000,http://localhost:5173"


settings = Settings()
