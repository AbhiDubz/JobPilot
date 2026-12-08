"""Persistence layer.

Two backends behind one protocol: Postgres via Supabase for the service, and
plain CSV/JSON so the CLI runs with zero credentials.
"""
from __future__ import annotations

from typing import Optional, Union
from pathlib import Path

from ..config import Settings, get_settings
from .base import JobRepository
from .files import FIELDNAMES, FileJobRepository, save
from .supabase_repo import (
    SupabaseJobRepository,
    SupabaseNotConfigured,
    make_client,
)


def get_repository(
    path: Optional[Union[str, Path]] = None,
    append: bool = True,
    settings: Optional[Settings] = None,
) -> JobRepository:
    """Pick a backend: an explicit file path wins, else Supabase if configured.

    Raises :class:`SupabaseNotConfigured` only when Supabase is the sole
    remaining option and has no credentials.
    """
    if path is not None:
        return FileJobRepository(path, append=append)
    return SupabaseJobRepository(settings=settings)


__all__ = [
    "FIELDNAMES",
    "FileJobRepository",
    "JobRepository",
    "SupabaseJobRepository",
    "SupabaseNotConfigured",
    "get_repository",
    "make_client",
    "save",
]
