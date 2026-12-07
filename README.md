# Pantau Harga Pangan — Fase 1

Pipeline ingest harian + API + dashboard. Dasar untuk riset conformal prediction pada harga pangan.

## Jalankan
    cp .env.example .env      # sudah ada .env default
    docker compose up --build
- Dashboard: http://localhost:3000
- API docs:  http://localhost:8000/docs

Saat pertama jalan, backend mem-backfill ~3 tahun data (synthetic: beberapa detik).
Setelah itu data ditarik otomatis tiap hari pukul 08:00 WIB (7 hari terakhir ditarik ulang untuk menangkap revisi).

## Pindah ke data PIHPS
1. Verifikasi endpoint (lihat docstring di `backend/app/ingest/pihps.py`), sesuaikan URL/NAME_MAP/parser.
2. Set `PRICE_SOURCE=pihps` di `.env`, lalu `docker compose up --build`.
Data tiap sumber disimpan terpisah (kolom `source`), jadi data simulasi dan data nyata tidak tercampur.

## Struktur
    backend/app/ingest/   base.py (kontrak), synthetic.py, pihps.py, service.py (clean + upsert + log)
    backend/app/main.py   endpoint: /api/meta /api/latest /api/prices /api/ingest/status /api/ingest/run
    frontend/src/App.jsx  dashboard (kartu harga, grafik, status ingest)

## Tabel
prices (data bersih) · raw_payloads (respons mentah sumber) · ingest_runs (log tiap tarikan)
