"""Job source registry."""
from __future__ import annotations

from .base import JobSource
from .greenhouse import GreenhouseSource
from .lever import LeverSource
from .linkedin_apify import LinkedInApifySource
from .remoteok import RemoteOKSource

#: name -> source class
REGISTRY = {
    RemoteOKSource.name: RemoteOKSource,
    GreenhouseSource.name: GreenhouseSource,
    LeverSource.name: LeverSource,
    LinkedInApifySource.name: LinkedInApifySource,
}


def get_source(name: str) -> JobSource:
    try:
        return REGISTRY[name]()
    except KeyError as exc:
        raise ValueError(
            f"Unknown source {name!r}. Available: {', '.join(REGISTRY)}"
        ) from exc


__all__ = ["JobSource", "REGISTRY", "get_source"]
