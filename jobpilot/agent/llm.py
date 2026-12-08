"""Gemini-driven action selection, constrained to the typed action space.

The model's output is structured — ``response_schema=WireAction`` — not free
text that gets regexed. What comes back still passes through both validation
layers before anything touches the page.
"""
from __future__ import annotations

from typing import List, Optional, Tuple

from pydantic import BaseModel

from ..config import get_settings
from .actions import WireAction
from .profile import Profile
from .serializer import PageSnapshot

DEFAULT_MODEL = "gemini-2.5-flash"


class MalformedModelOutput(Exception):
    # The model's response did not match the action schema. Recoverable:
    # the loop feeds the schema error back and re-prompts, exactly like an
    # invalid action.
    def __init__(self, raw, error):
        super().__init__(str(error))
        self.raw = raw

SYSTEM_PROMPT = """You are JobPilot, an agent filling out a job application \
form in a web browser on behalf of an applicant.

Rules, in priority order:
1. GROUNDING. Every value you type must come from the APPLICANT PROFILE \
below — verbatim or lightly rephrased. If the form asks something the \
profile does not answer (salary expectations, graduation dates, demographic \
questions, anything at all), emit op=request_human with the exact question \
as the reason. NEVER guess. NEVER invent. An empty optional field is better \
than an invented answer.
2. One action per turn. You will see a fresh snapshot after each action.
3. Work top-to-bottom through required fields first. Refs (e1, e7, ...) are \
the ONLY way to address elements; use exactly the refs shown in the snapshot.
4. select is only for real <select> elements, and the option must be copied \
verbatim from the offered list. Custom dropdowns (an input showing \
'Select...' or role=combobox) are searchable: FILL the input with your \
value first — the option list filters — then CLICK the matching option in \
the next snapshot. Never scroll to hunt for options.
5. upload only with a file path listed in the profile.
6. If a CAPTCHA or login wall PREVENTS you from filling the form, emit request_human. A captcha widget merely sitting near the submit button is not a blocker: fill the form normally and click submit at the end — the system gates the actual submission.
7. When every required field is filled and verified, click the submit \
button. (In dry-run mode the system will stop you before it goes through — \
clicking submit is how you signal the form is complete.)
8. If a previous action failed or was rejected, the error is shown in \
HISTORY. Do something different, do not repeat it verbatim.
Optional demographic/EEO survey questions: skip them entirely; do not \
answer, do not request a human for them unless they are required."""


class SelectionContext(BaseModel):
    profile_text: str
    job_title: str = ""
    job_company: str = ""
    job_url: str = ""
    snapshot_text: str
    history: List[str] = []
    feedback: str = ""


class LLMUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0


class GeminiSelector:
    def __init__(self, model: Optional[str] = None, api_key: Optional[str] = None):
        from google import genai  # lazy: only the agent path needs it

        settings = get_settings()
        self._genai = genai
        self.model = model or settings.gemini_model or DEFAULT_MODEL
        self.client = genai.Client(api_key=api_key or None)  # None → env var

    def select(self, ctx: SelectionContext) -> Tuple[str, WireAction, LLMUsage]:
        from google.genai import types

        parts = [
            ctx.profile_text,
            "",
            f"JOB: {ctx.job_title} at {ctx.job_company}",
            f"JOB URL: {ctx.job_url}",
            "",
            "CURRENT PAGE SNAPSHOT:",
            ctx.snapshot_text,
        ]
        if ctx.history:
            parts += ["", "HISTORY (oldest first):"] + ctx.history[-10:]
        if ctx.feedback:
            parts += ["", f"YOUR LAST ACTION WAS REJECTED: {ctx.feedback}"]
        parts += ["", "Choose exactly one next action."]

        import time as _time

        last_exc = None
        for attempt in range(3):  # transport-level retries only
            try:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents="\n".join(parts),
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        response_mime_type="application/json",
                        response_schema=WireAction,
                        temperature=0.2,
                        max_output_tokens=2048,
                    ),
                )
                break
            except Exception as exc:
                last_exc = exc
                _time.sleep(2.0 * (attempt + 1))
        else:
            raise last_exc

        raw = response.text or ""
        try:
            wire = WireAction.model_validate_json(raw)
        except Exception as exc:
            raise MalformedModelOutput(raw, exc)
        meta = getattr(response, "usage_metadata", None)
        usage = LLMUsage(
            prompt_tokens=getattr(meta, "prompt_token_count", 0) or 0,
            completion_tokens=getattr(meta, "candidates_token_count", 0) or 0,
        )
        return raw, wire, usage
