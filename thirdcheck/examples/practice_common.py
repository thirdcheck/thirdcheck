"""Shared helpers for fictional Northbridge practice populations."""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = Path(__file__).resolve().parent
UTC = ZoneInfo("UTC")
CALLERS = ("NCB-RETAIL-01", "NCB-CARD-01", "NCB-MORT-01", "NCB-AUTO-01")


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(name: str, fields: list[str], rows: list[dict]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def require_unique(rows: list[dict], key: str = "id") -> None:
    values = [row[key] for row in rows]
    if len(values) != len(set(values)):
        raise SystemExit(f"Duplicate {key} values")
