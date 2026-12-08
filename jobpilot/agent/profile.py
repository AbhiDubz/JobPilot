"""The applicant profile: the only facts the agent may use.

The grounding rule the whole system enforces: the model may *phrase* an
answer, it may never *invent* one. Anything a form asks that this file does
not answer becomes ``RequestHuman`` — the deliberate refusal path. Graduation
dates, salary expectations, and work-authorization status are exactly the
fields a naive agent hallucinates onto a real application.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

import yaml
from pydantic import BaseModel, Field


class Profile(BaseModel):
    full_name: str = ""
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: Dict[str, str] = Field(default_factory=dict)   # linkedin, github…
    resume_path: str = ""
    cover_letter_path: str = ""
    work_authorization: str = ""
    # Question → answer, for recurring free-text prompts. Matching is the
    # model's job; inventing answers is not.
    answers: Dict[str, str] = Field(default_factory=dict)
    # company name → {question: answer} overriding `answers`.
    company_overrides: Dict[str, Dict[str, str]] = Field(default_factory=dict)

    @classmethod
    def load(cls, path) -> "Profile":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        prof = cls(**data)
        if prof.full_name and not prof.first_name:
            parts = prof.full_name.split()
            prof.first_name = parts[0]
            prof.last_name = " ".join(parts[1:]) if len(parts) > 1 else ""
        return prof

    def upload_paths(self) -> List[str]:
        """The only files an Upload action is allowed to touch."""
        return [p for p in (self.resume_path, self.cover_letter_path) if p]

    def answers_for(self, company: Optional[str]) -> Dict[str, str]:
        merged = dict(self.answers)
        if company:
            for key, override in self.company_overrides.items():
                if key.lower() == company.lower():
                    merged.update(override)
        return merged

    def to_prompt(self, company: Optional[str] = None) -> str:
        lines = ["APPLICANT PROFILE (the ONLY facts you may use):"]
        for k in ("full_name", "first_name", "last_name", "email", "phone",
                  "location", "work_authorization"):
            v = getattr(self, k)
            if v:
                lines.append(f"  {k}: {v}")
        for name, url in self.links.items():
            lines.append(f"  link/{name}: {url}")
        for p in self.upload_paths():
            lines.append(f"  file available for upload: {p}")
        qa = self.answers_for(company)
        if qa:
            lines.append("  Prepared answers to recurring questions:")
            for q, a in qa.items():
                lines.append(f"    Q: {q}\n    A: {a}")
        return "\n".join(lines)
