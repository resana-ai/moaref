"""Moaref's two prompts (product doc §7 "prompt list"), registered in Core's AI layer as
``prompts/moaref/share_message`` and ``prompts/moaref/campaign_announcement``.

Core renders them (``input`` holds the facts, ``language`` the locale's name), masks personal data,
picks a free model for the route, holds the organisation's AI budget and checks the answer against
the output schema. Moaref then checks every draft against the facts it sent
(:func:`moaref_api.domain.copy.problems`). Nothing else in Moaref asks a model: no candidate
scoring, no ranking, no suggesting people from an employee's contacts (§7).
"""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

_RULES = (
    "Use only facts present in the input; copy names, numbers and dates exactly as given. Never "
    "invent salaries, amounts, numbers, dates, benefits, requirements or claims. Never mention "
    "age, gender, marital status, religion, ethnicity, nationality, disability or appearance. No "
    "links, phone numbers, emails or hashtags. Write in {{ language }}."
)


class _Out(BaseModel):
    model_config = ConfigDict(extra="ignore")


@dataclass(frozen=True)
class Prompt[T: BaseModel]:
    id: str
    title: str
    system: str
    user: str
    output: type[T]
    route: Literal["fast", "smart"] = "fast"
    temperature: float = 0.3
    max_tokens: int = 600

    def spec(self) -> dict[str, Any]:
        """The body of Core's ``PUT /ai/prompts/{id}``; Core keeps one version per digest."""
        return {
            "title": self.title,
            "system": self.system,
            "user": self.user,
            "output_schema": self.output.model_json_schema(),
            "params": {
                "route": self.route,
                "temperature": self.temperature,
                "max_tokens": self.max_tokens,
            },
        }


class ShareOption(_Out):
    tone: Literal["friendly", "professional", "short"] = "friendly"
    text: str = Field(max_length=400)


class ShareMessages(_Out):
    options: list[ShareOption] = Field(min_length=1, max_length=5)


SHARE_MESSAGE: Prompt[ShareMessages] = Prompt(
    id="prompts/moaref/share_message",
    title="Share message for an employee's referral link",
    system=(
        "You write short messages an employee sends to friends (Bale, Telegram, WhatsApp) to share "
        "a job opening at their company. Write three options of at most 200 characters each: one "
        "friendly, one professional, one very short. Speak as the employee, in the first person, "
        "and name the job title exactly as given. The link is added after the text automatically. "
        'Return only one JSON object with an "options" array. Each item has a "tone" '
        '("friendly", "professional" or "short") and the message in "text". ' + _RULES
    ),
    user=(
        "Job title: {{ input.title }}\n"
        "Company: {{ input.company }}\n"
        "{% if input.city %}City: {{ input.city }}\n{% endif %}"
        "{% if input.remote %}Remote work: yes\n{% endif %}"
        "{% if input.department %}Team: {{ input.department }}\n{% endif %}"
        "{% if input.summary %}What the job ad says: {{ input.summary }}\n{% endif %}"
    ),
    output=ShareMessages,
    temperature=0.6,
)


class Announcement(_Out):
    text: str = Field(max_length=900)


CAMPAIGN_ANNOUNCEMENT: Prompt[Announcement] = Prompt(
    id="prompts/moaref/campaign_announcement",
    title="Referral campaign announcement",
    system=(
        "You draft the message HR sends to employees about a referral campaign, at most 500 "
        "characters. Say which jobs it covers, when it runs and how the reward changes, exactly "
        "as the input states them, and invite people to share their personal links. HR edits "
        "and approves the text before anyone sees it. " + _RULES
    ),
    user=(
        "Campaign: {{ input.name }}\n"
        "Runs from {{ input.starts }} to {{ input.ends }}\n"
        "Reward change: {{ input.reward_change }}\n"
        "Tone: {{ input.tone }}\n"
        "Jobs:\n{% for job in input.jobs %}- {{ job }}\n{% endfor %}"
    ),
    output=Announcement,
    max_tokens=500,
    temperature=0.4,
)

PROMPTS: tuple[Prompt[Any], ...] = (SHARE_MESSAGE, CAMPAIGN_ANNOUNCEMENT)
