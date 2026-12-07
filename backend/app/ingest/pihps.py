"""Adapter PIHPS Nasional (Bank Indonesia).

!!! BELUM TERVERIFIKASI !!!
PIHPS tidak punya API publik resmi. URL & parameter di bawah berasal dari ingatan tentang
endpoint internal situsnya dan bisa berubah/salah. Sebelum dipakai:
  1. Buka https://www.bi.go.id/hargapangan -> DevTools -> tab Network (XHR).
  2. Pilih "Tabel Harga", harian, pasar tradisional, lalu salin URL request datanya.
  3. Samakan PIHPS_BASE_URL, params, NAME_MAP, dan bentuk JSON di parse_payload().
  4. Cek ketentuan penggunaan data, jaga kesopanan (rate limit, cache), dan cantumkan sumber.
"""
from __future__ import annotations

import re
import time
from datetime import date, datetime, timedelta
from typing import Any

import httpx

from ..config import settings
from .base import PriceRecord

DATE_KEY = re.compile(r"^\d{2}/\d{2}/\d{4}$")

# awalan nama baris di PIHPS (huruf kecil) -> key komoditas internal. SESUAIKAN setelah inspeksi.
NAME_MAP = {
    "beras kualitas medium i": "beras_medium",
    "cabai merah keriting": "cabai_merah_keriting",
    "cabai rawit merah": "cabai_rawit_merah",
    "bawang merah": "bawang_merah",
    "bawang putih": "bawang_putih",
    "telur ayam": "telur_ayam",
    "daging ayam": "daging_ayam",
    "minyak goreng curah": "minyak_goreng",
    "gula pasir lokal": "gula_pasir",
}

WINDOW_DAYS = 31
PAUSE_SECONDS = 1.0


def _num(v: Any) -> float | None:
    if v is None:
        return None
    s = str(v).strip().replace(".", "").replace(",", ".")
    if s in ("", "-", "0"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def parse_payload(payload: dict) -> list[PriceRecord]:
    """Asumsi bentuk: {"data": [{"name": "...", "01/01/2024": "14.000", ...}, ...]} (nasional)."""
    out: list[PriceRecord] = []
    for row in payload.get("data", []):
        name = str(row.get("name", "")).strip().lower()
        key = next((v for k, v in NAME_MAP.items() if name.startswith(k)), None)
        if key is None:
            continue
        for col, val in row.items():
            if DATE_KEY.match(col):
                price = _num(val)
                if price is not None:
                    d = datetime.strptime(col, "%d/%m/%Y").date()
                    out.append(PriceRecord(d, key, "Nasional", price))
    return out


class PihpsSource:
    name = "pihps"

    def fetch(self, start: date, end: date):
        records: list[PriceRecord] = []
        raws: list[dict] = []
        headers = {"User-Agent": "Mozilla/5.0 (riset-akademik; food-price-monitor)", "Accept": "application/json"}
        with httpx.Client(timeout=30, headers=headers, follow_redirects=True) as client:
            cur = start
            while cur <= end:
                win_end = min(cur + timedelta(days=WINDOW_DAYS - 1), end)
                params = {
                    "price_type_id": 1,  # 1 = pasar tradisional (verifikasi)
                    "comcat_id": "",
                    "province_id": "",
                    "regency_id": "",
                    "market_id": "",
                    "tipe_laporan": 1,
                    "start_date": cur.isoformat(),
                    "end_date": win_end.isoformat(),
                }
                r = client.get(settings.pihps_base_url, params=params)
                r.raise_for_status()
                payload = r.json()
                raws.append({"params": params, "payload": payload})
                records.extend(parse_payload(payload))
                cur = win_end + timedelta(days=1)
                time.sleep(PAUSE_SECONDS)
        return records, raws
