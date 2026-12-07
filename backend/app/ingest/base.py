from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol


@dataclass(frozen=True)
class PriceRecord:
    date: date
    commodity: str
    province: str
    price: float


class PriceSource(Protocol):
    name: str

    def fetch(self, start: date, end: date) -> tuple[list[PriceRecord], list[dict[str, Any]]]:
        """Kembalikan (records, raw_payloads). raw_payloads = [{'params':..., 'payload':...}]."""
        ...
