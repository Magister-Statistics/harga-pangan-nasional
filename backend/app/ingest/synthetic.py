"""Sumber data simulasi.

Deterministik: seri dibangkitkan sekali dari EPOCH sampai HORIZON dengan seed tetap,
lalu diiris per tanggal. Jadi data 'harian' yang ditarik besok konsisten dengan yang
ditarik hari ini, dan hasil riset bisa direproduksi.

Sifat yang sengaja dimasukkan (relevan dengan riset conformal):
tren, musiman tahunan, lonjakan menjelang Lebaran, noise AR(1) berekor tebal,
dan guncangan acak yang meluruh -> melanggar exchangeability.
"""
from __future__ import annotations

import zlib
from datetime import date, timedelta
from functools import lru_cache

import numpy as np

from ..catalog import COMMODITIES, PROVINCES
from .base import PriceRecord

EPOCH = date(2020, 1, 1)
HORIZON = date(2030, 12, 31)
N_TOTAL = (HORIZON - EPOCH).days + 1
T_REF = (date(2026, 1, 1) - EPOCH).days

LEBARAN = [
    date(2020, 5, 24), date(2021, 5, 13), date(2022, 5, 2), date(2023, 4, 22),
    date(2024, 4, 10), date(2025, 3, 31), date(2026, 3, 20), date(2027, 3, 9),
    date(2028, 2, 26), date(2029, 2, 14), date(2030, 2, 4),
]

# (harga dasar 1 Jan 2026, tren/thn, amp. musiman, amp. Lebaran, sd noise, AR phi, p(guncangan), sd guncangan)
PARAMS = {
    "beras_medium":         (16700, 0.04, 0.03, 0.02, 0.0020, 0.95, 0.0010, 0.04),
    "cabai_merah_keriting": (70000, 0.05, 0.20, 0.15, 0.0200, 0.93, 0.0100, 0.15),
    "cabai_rawit_merah":    (75000, 0.05, 0.22, 0.18, 0.0250, 0.93, 0.0120, 0.18),
    "bawang_merah":         (42000, 0.04, 0.15, 0.10, 0.0150, 0.94, 0.0080, 0.12),
    "bawang_putih":         (38000, 0.03, 0.08, 0.05, 0.0080, 0.95, 0.0050, 0.08),
    "telur_ayam":           (29500, 0.04, 0.05, 0.06, 0.0060, 0.94, 0.0040, 0.06),
    "daging_ayam":          (38000, 0.04, 0.05, 0.06, 0.0060, 0.94, 0.0040, 0.06),
    "minyak_goreng":        (21000, 0.03, 0.02, 0.03, 0.0030, 0.96, 0.0020, 0.05),
    "gula_pasir":           (19600, 0.03, 0.03, 0.04, 0.0030, 0.96, 0.0020, 0.05),
}
PROV_FACTOR = {"Nasional": 1.0, "DKI Jakarta": 1.05, "Jawa Barat": 0.98, "Jawa Tengah": 0.95, "Jawa Timur": 0.96}


@lru_cache(maxsize=None)
def _series(commodity: str, province: str) -> np.ndarray:
    base, trend, s_amp, e_amp, sd, phi, p_shock, shock_sd = PARAMS[commodity]
    rng = np.random.default_rng(zlib.crc32(f"{commodity}|{province}".encode()))
    t = np.arange(N_TOTAL)
    phase = (zlib.crc32(commodity.encode()) % 628) / 100
    logp = (
        np.log(base * PROV_FACTOR[province])
        + trend * (t - T_REF) / 365.25
        + s_amp * np.sin(2 * np.pi * t / 365.25 + phase)
    )
    for L in LEBARAN:  # puncak ~10 hari sebelum Lebaran
        c = (L - EPOCH).days - 10
        logp = logp + e_amp * np.exp(-0.5 * ((t - c) / 12) ** 2)

    eps = rng.standard_t(df=5, size=N_TOTAL) * sd
    shocks = (rng.random(N_TOTAL) < p_shock) * rng.normal(0, shock_sd, N_TOTAL)
    ar = np.zeros(N_TOTAL)
    decay = 0.0
    for i in range(N_TOTAL):
        ar[i] = (phi * ar[i - 1] if i else 0.0) + eps[i]
        decay = 0.97 * decay + shocks[i]
        logp[i] += ar[i] + decay
    return np.round(np.exp(logp) / 50) * 50  # dibulatkan ke Rp50 seperti harga pasar


class SyntheticSource:
    name = "synthetic"

    def fetch(self, start: date, end: date):
        end = min(end, HORIZON)
        start = max(start, EPOCH)
        records: list[PriceRecord] = []
        for c in COMMODITIES:
            for p in PROVINCES:
                s = _series(c, p)
                d = start
                while d <= end:
                    records.append(PriceRecord(d, c, p, float(s[(d - EPOCH).days])))
                    d += timedelta(days=1)
        return records, []  # tidak ada payload mentah untuk data simulasi
