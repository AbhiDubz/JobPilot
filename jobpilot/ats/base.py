"""ATS adapter interface.

The generic agent does the filling; the adapter supplies the scaffolding it
cannot guess: recognizing the board, getting from a posting page to the
actual form, and knowing what that board's submit button looks like — which
is what the dry-run gate keys on.
"""
from __future__ import annotations

from pydantic import BaseModel


class PrepareResult(BaseModel):
    ok: bool = True
    reason: str = ""
    category: str = ""


class ATSAdapter:
    name = "base"

    @staticmethod
    def matches(url: str, page) -> bool:
        raise NotImplementedError

    def prepare(self, session) -> PrepareResult:
        """Get from the entry URL to a page where the form is present."""
        return PrepareResult()

    def is_submit(self, element: dict) -> bool:
        """Is this element the final submit control? The dry-run gate asks."""
        raise NotImplementedError
