"""Base class every job source implements."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable

from ..models import Job


class JobSource(ABC):
    """A pluggable job board.

    Subclasses implement :meth:`fetch`. The CLI discovers sources by the
    ``name`` attribute, so keep it short and lowercase (e.g. ``remoteok``).
    """

    name: str = "base"
    #: Whether this source needs credentials (an API key/token) to run.
    requires_credentials: bool = False

    def setup_problem(self) -> str:
        """Return why this source can't run right now, or "" if it's ready."""
        return ""

    @abstractmethod
    def fetch(
        self,
        query: str,
        location: str = "",
        limit: int = 25,
    ) -> Iterable[Job]:
        """Yield up to ``limit`` jobs matching ``query`` / ``location``."""
        raise NotImplementedError
