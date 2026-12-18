"""Typed payloads of the Core Platform API (/platform/v1) that this product uses."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class OrgRef(BaseModel):
    id: str
    name: str
    role: str | None = None


class PlatformUser(BaseModel):
    id: str
    name: str
    email: str | None = None
    phone: str | None = None  # verified mobile (E.164) from Sign in with Resana
    locale: Literal["fa", "en"] = "fa"
    orgs: list[OrgRef] = Field(default_factory=list)


class OrgMember(BaseModel):
    user_id: str
    name: str
    role: str
    department: str | None = None


class OtpChallenge(BaseModel):
    id: str
    expires_at: datetime
    destination_masked: str


class Upload(BaseModel):
    file_id: str
    upload_url: str
    expires_at: datetime


class Recipient(BaseModel):
    """A Resana user, or a contact without an account (candidate, referee); Core never stores it."""

    user_id: str | None = None
    phone: str | None = None
    email: str | None = None
    chat_id: str | None = None  # a Bale/Telegram chat that has not been linked to a user yet
    locale: Literal["fa", "en"] = "fa"


type Channel = Literal["in_app", "push", "email", "sms", "telegram", "bale"]


def _in_app() -> list[Channel]:
    return ["in_app"]


class Notification(BaseModel):
    recipient: Recipient
    template: str  # e.g. "moaref.reward_approved"
    data: dict[str, Any] = Field(default_factory=dict)
    channels: list[Channel] = Field(default_factory=_in_app)
    org_id: str | None = None
    respect_quiet_hours: bool = True
    idempotency_key: str | None = None
    # the organisation's bot (Core connection) the Bale/Telegram part goes through
    connection_id: str | None = None
    # try the channels other than in_app one at a time, the next only when one fails for good
    failover: bool = False


class Entitlements(BaseModel):
    plan: str
    limits: dict[str, int] = Field(default_factory=dict)  # -1 = unlimited
    features: list[str] = Field(default_factory=list)

    @field_validator("limits", mode="before")
    @classmethod
    def _unlimited(cls, value: Any) -> Any:
        """Resana Core sends ``null`` for an unlimited allowance; this product uses -1."""
        if isinstance(value, dict):
            return {key: -1 if limit is None else limit for key, limit in value.items()}
        return value

    def limit(self, key: str) -> int:
        return self.limits.get(key, 0)

    def has(self, feature: str) -> bool:
        return feature in self.features


PolicyDecision = Literal["allow", "approval", "deny"]


class PolicyCheck(BaseModel):
    """Core's answer to ``POST /policies/check``. ``approval_id`` is set when a person's approval
    let this one call through (a one-shot grant, used up by the check)."""

    decision: PolicyDecision
    reason: str = ""
    approval_id: str | None = None
