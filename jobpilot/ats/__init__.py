"""ATS adapters and detection."""
from __future__ import annotations

from typing import Optional

from .base import ATSAdapter, PrepareResult
from .greenhouse import GreenhouseAdapter
from .lever import LeverAdapter

ADAPTERS = [GreenhouseAdapter, LeverAdapter]


def detect_adapter(url: str, page=None) -> Optional[ATSAdapter]:
    for cls in ADAPTERS:
        if cls.matches(url, page):
            return cls()
    return None


__all__ = ["ATSAdapter", "PrepareResult", "GreenhouseAdapter",
           "LeverAdapter", "detect_adapter", "ADAPTERS"]
