"""AI in Moaref (ADR 0015): drafts from Resana Core's AI layer; rules decide what is shown.

Moaref has no model router, provider or key of its own. It registers its two prompts in Core
(``PUT /platform/v1/ai/prompts/{id}``) and runs them there
(``POST /platform/v1/ai/chat/completions`` with ``prompt_id``) for the organisation whose AI
budget pays; Core masks personal data, picks a free model for the route and checks the answer
against the prompt's output schema. Every draft has
a ready-made text of the same shape, used when Core says no (budget spent, no model free, an answer
off its schema) or the draft breaks a rule: no caller waits on AI.
"""

from typing import Any, Literal

import structlog
from fastapi import Request
from prometheus_client import Counter
from pydantic import BaseModel, ValidationError

from moaref_api.ai.prompts import CAMPAIGN_ANNOUNCEMENT, PROMPTS, SHARE_MESSAGE, Prompt
from moaref_api.errors import Problem
from moaref_api.platform import Platform

log = structlog.get_logger()

type Reason = Literal["disabled", "budget", "unavailable", "invalid_output", "rules"]

AI_DRAFTS = Counter(
    "moaref_ai_drafts_total",
    "Drafts by prompt and where the shown text came from (ai or template)",
    ["prompt", "source"],
)


class AiUnavailable(Exception):  # noqa: N818 - a state, not a bug: callers use the ready-made text
    def __init__(self, reason: Reason) -> None:
        super().__init__(reason)
        self.reason: Reason = reason


def reason_for(code: str | None) -> Reason:
    """Why Core gave no draft, from its problem code."""
    if code == "CORE_AI_BUDGET_EXCEEDED":
        return "budget"
    if code == "CORE_AI_INVALID_OUTPUT":
        return "invalid_output"
    return "unavailable"


class Drafts:
    """Runs Moaref's prompts in Core. Each prompt is registered once per process (Core keeps one
    version per digest, so registering again is harmless) and again if Core no longer has it."""

    def __init__(self, platform: Platform, *, enabled: bool = True) -> None:
        self._platform = platform
        self._enabled = enabled
        self._versions: dict[str, str] = {}

    async def _register(self, prompt: Prompt[Any]) -> None:
        answer = await self._platform.register_prompt(prompt.id, prompt.spec())
        self._versions[prompt.id] = f"{prompt.id}@{answer.get('version')}"

    async def _run(
        self, prompt: Prompt[Any], *, facts: dict[str, Any], locale: str, org_id: str
    ) -> dict[str, Any]:
        if prompt.id not in self._versions:
            await self._register(prompt)
        try:
            return await self._platform.run_prompt(
                prompt_id=prompt.id, input=facts, locale=locale, org_id=org_id
            )
        except Problem as exc:
            if exc.status != 404:
                raise
        await self._register(prompt)  # Core lost it (a fresh database): register, try once more
        return await self._platform.run_prompt(
            prompt_id=prompt.id, input=facts, locale=locale, org_id=org_id
        )

    async def run[T: BaseModel](
        self, prompt: Prompt[T], *, facts: dict[str, Any], locale: str, org_id: str
    ) -> tuple[T, str]:
        """The validated output and the prompt version that wrote it, or :class:`AiUnavailable`."""
        if not self._enabled:
            raise AiUnavailable("disabled")
        try:
            answer = await self._run(prompt, facts=facts, locale=locale, org_id=org_id)
        except Problem as exc:
            code = getattr(exc, "upstream_code", None)
            reason = reason_for(code)
            log.info("ai_draft_unavailable", prompt=prompt.id, reason=reason, code=code)
            raise AiUnavailable(reason) from exc
        try:
            output = prompt.output.model_validate(answer.get("output") or {})
        except ValidationError as exc:
            raise AiUnavailable("invalid_output") from exc
        version = answer.get("prompt_version") or self._versions.get(prompt.id, prompt.id)
        return output, str(version)


def get_drafts(request: Request) -> Drafts:
    drafts: Drafts = request.app.state.drafts
    return drafts


__all__ = [
    "AI_DRAFTS",
    "CAMPAIGN_ANNOUNCEMENT",
    "PROMPTS",
    "SHARE_MESSAGE",
    "AiUnavailable",
    "Drafts",
    "Prompt",
    "Reason",
    "get_drafts",
    "reason_for",
]
