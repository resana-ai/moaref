"""Drafts of share messages and campaign announcements (AI from Core when it can, rules decide)."""

from typing import Literal

from pydantic import BaseModel, Field

Source = Literal["ai", "template"]
Reason = Literal["disabled", "budget", "unavailable", "invalid_output", "rules"]


class DraftIn(BaseModel):
    locale: Literal["fa", "en"] = "fa"


class AnnouncementDraftIn(DraftIn):
    tone: Literal["friendly", "professional"] = "friendly"


class ShareOptionOut(BaseModel):
    tone: Literal["friendly", "professional", "short"]
    text: str = Field(description="At most 200 characters; send it with the link after it")
    source: Source


class ShareDraftsOut(BaseModel):
    url: str = Field(description="The employee's link, added after whichever text they pick")
    options: list[ShareOptionOut]
    reason: Reason | None = Field(
        None, description="Why some or all options are the ready-made texts"
    )
    prompt_version: str | None = Field(None, description="Core prompt that wrote the AI options")


class AnnouncementDraftOut(BaseModel):
    text: str = Field(
        description="At most 500 characters; HR edits it and saves it on the campaign"
    )
    source: Source
    reason: Reason | None = None
    prompt_version: str | None = None
