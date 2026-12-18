from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MemberIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    mobile: str | None = Field(None, max_length=32)
    email: str | None = Field(None, max_length=200)
    employee_code: str | None = Field(None, max_length=40)
    department: str | None = Field(None, max_length=120)
    send_invite: bool = True


class MemberPatch(BaseModel):
    department: str | None = Field(None, max_length=120)
    employee_code: str | None = Field(None, max_length=40)
    status: Literal["left"] | None = Field(None, description="Deactivate when the person leaves")


class MemberOut(BaseModel):
    id: str
    name: str
    employee_code: str | None
    department: str | None
    status: Literal["invited", "active", "left", "suspended"]
    resana_user_id: str | None
    joined_at: datetime | None
    left_at: datetime | None
    suspension: dict[str, object] | None
    bots: list[str]
    terms_current: bool
    invite: dict[str, object] | None = None
    links: int = 0
    referrals: int = 0
    hires: int = 0
    points: int = 0
    version: int
    created_at: datetime


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class MemberImportIn(BaseModel):
    file_id: str
    dry_run: bool = True
    send_invites: bool = True


class MemberBulkIn(BaseModel):
    member_ids: list[str] = Field(min_length=1, max_length=100)
    action: Literal["resend_invite", "set_department", "deactivate"]
    department: str | None = Field(None, max_length=120)


class InviteLinkIn(BaseModel):
    allowed_domains: list[str] = Field(min_length=1, max_length=10)
    expires_in_days: int = Field(30, ge=1, le=90)
    max_uses: int | None = Field(None, ge=1, le=10_000)


class InviteLinkOut(BaseModel):
    id: str
    allowed_domains: list[str]
    expires_at: datetime
    max_uses: int | None
    uses: int
    revoked_at: datetime | None
    created_at: datetime
    url: str | None = Field(None, description="Shown once, when the link is created")


class JoinIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class JoinOut(BaseModel):
    org_id: str
    member_id: str
    status: str
    programs_to_accept: list[str]
