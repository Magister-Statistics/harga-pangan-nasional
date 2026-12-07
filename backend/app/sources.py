"""Metadata sumber data & deskripsi sistem penarikan, untuk ditampilkan di UI."""
from .config import settings

SOURCES = {
    "synthetic": {
        "label": "Data simulasi (synthetic)",
        "kind": "simulasi",
        "url": None,
        "method": "Dibangkitkan oleh kode (deterministik, seed tetap): tren + musiman + lonjakan Lebaran + noise + guncangan.",
        "coverage": "9 komoditas × 5 wilayah, harian",
        "caveat": "Bukan harga pasar sebenarnya. Hanya untuk pengembangan; jangan dikutip di tesis/publikasi.",
    },
    "pihps": {
        "label": "PIHPS Nasional — Bank Indonesia",
        "kind": "data nyata",
        "url": "https://www.bi.go.id/hargapangan",
        "method": "Mengambil JSON dari endpoint internal situs PIHPS (bukan API resmi), jendela 31 hari per request, jeda 1 detik.",
        "coverage": "Harga pasar tradisional, tingkat nasional, harian",
        "caveat": "Endpoint tidak resmi dan bisa berubah. Periksa ketentuan penggunaan data dan cantumkan sumber.",
    },
}


def pipeline_info() -> dict:
    return {
        "schedule": f"Setiap hari pukul {settings.ingest_hour:02d}:00 ({settings.timezone})",
        "backfill_days": settings.backfill_days,
        "daily_pull_days": settings.daily_pull_days,
        "pihps_verified": settings.pihps_verified,
        "steps": [
            "Startup: jika tabel kosong, isi riwayat (backfill); jika ada celah, tambal dari tanggal terakhir.",
            f"Terjadwal: tarik ulang {settings.daily_pull_days} hari terakhir untuk menangkap revisi data.",
            "Respons mentah dari sumber eksternal disimpan di tabel raw_payloads (audit & reproduksibilitas).",
            "Pembersihan: buang harga kosong/≤0/tak valid dan duplikat (tanggal, komoditas, wilayah).",
            "Upsert idempoten ke tabel prices — aman dijalankan berulang, tidak menggandakan data.",
            "Setiap tarikan dicatat di ingest_runs (status, jumlah diambil/disimpan/dibuang, pesan error).",
        ],
    }