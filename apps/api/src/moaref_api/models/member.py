"""Members (referrers), invitations, personal share links and click events."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, Identity, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from moaref_api.db import Base, TenantMixin, TimestampMixin, VersionMixin, utcnow


class Member(TenantMixin, TimestampMixin, VersionMixin, Base):
    """An employee in the referral program; ``invited`` until they join with Sign in with Resana."""

    __tablename__ = "members"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    resana_user_id: Mapped[str | None] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(120))
    employee_code: Mapped[str | None] = mapped_column(String(40))
    department: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16), default="invited")
    suspension: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    leaderboard_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    show_name_on_links: Mapped[bool] = mapped_column(Boolean, default=False)
    channel_links: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    channels: Mapped[list[str]] = mapped_column(JSONB, default=list)
    language: Mapped[str] = mapped_column(String(2), default="fa")
    name_search: Mapped[str] = mapped_column(String(240), default="")
    joined_at: Mapped[datetime | None]
    left_at: Mapped[datetime | None]

    __table_args__ = (
        Index(
            "uq_members_user",
            "tenant_id",
            "resana_user_id",
            unique=True,
            postgresql_where="resana_user_id IS NOT NULL",
        ),
        Index(
            "uq_members_code",
            "tenant_id",
            "employee_code",
            unique=True,
            postgresql_where="employee_code IS NOT NULL",
        ),
    )


class MemberInvitation(TenantMixin, Base):
    __tablename__ = "member_invitations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(40), index=True)
    channel: Mapped[str] = mapped_column(String(8))  # sms | email
    target_hmac: Mapped[str] = mapped_column(String(80))
    target_enc: Mapped[str] = mapped_column(String(400))  # needed to resend; deleted on accept
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    sent_count: Mapped[int] = mapped_column(Integer, default=1)
    expires_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(10), default="pending")
    import_job_id: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class InviteLink(TenantMixin, Base):
    """Join link limited to the organisation's email domains."""

    __tablename__ = "invite_links"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    allowed_domains: Mapped[list[str]] = mapped_column(JSONB, default=list)
    expires_at: Mapped[datetime]
    max_uses: Mapped[int | None] = mapped_column(Integer)
    uses: Mapped[int] = mapped_column(Integer, default=0)
    revoked_at: Mapped[datetime | None]
    created_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class BotConnection(TenantMixin, Base):
    """The organisation's Bale or Telegram bot, connected at Core as a ``messenger_bot``: Core
    keeps the bot's token and hands its updates to Moaref's hook. Moaref keeps which connection
    it is and the bot's username, for ``start=`` deep links."""

    __tablename__ = "bot_connections"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # Core's connection id
    provider: Mapped[str] = mapped_column(String(10))  # bale | telegram
    bot_username: Mapped[str] = mapped_column(String(64))
    title: Mapped[str | None] = mapped_column(String(120))
    connected_by: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    revoked_at: Mapped[datetime | None]

    __table_args__ = (
        Index(
            "uq_bot_connections_live",
            "tenant_id",
            "provider",
            unique=True,
            postgresql_where="revoked_at IS NULL",
        ),
    )


class BotUpdate(TenantMixin, Base):
    """A bot update Moaref took: Core delivers each at least once, Moaref handles it once."""

    __tablename__ = "bot_updates"

    connection_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    update_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    received_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)


class ChannelLinkToken(TenantMixin, Base):
    """``start=<token>`` deep link that binds a Bale/Telegram chat to a member."""

    __tablename__ = "channel_link_tokens"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(40))
    channel: Mapped[str] = mapped_column(String(10))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


class ShareLink(TenantMixin, Base):
    __tablename__ = "share_links"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    member_id: Mapped[str] = mapped_column(String(40), index=True)
    job_id: Mapped[str] = mapped_column(String(40), index=True)
    campaign_id: Mapped[str | None] = mapped_column(String(40))
    code: Mapped[str] = mapped_column(String(8), unique=True)
    show_name: Mapped[bool] = mapped_column(Boolean, default=False)
    card_template_version: Mapped[int] = mapped_column(Integer, default=1)
    revoked_at: Mapped[datetime | None]
    revoked_by: Mapped[str | None] = mapped_column(String(10))  # member | hr | system | ops
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (
        Index(
            "uq_share_links_active",
            "member_id",
            "job_id",
            "campaign_id",
            unique=True,
            postgresql_where="revoked_at IS NULL",
            postgresql_nulls_not_distinct=True,
        ),
    )


class LinkEvent(TenantMixin, Base):
    """Click and conversion events without personal data (ClickHouse in production when
    ``MOAREF_CLICKHOUSE_URL`` is set; this table serves small installs and development)."""

    __tablename__ = "link_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    link_id: Mapped[str] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(12))  # click | form_start | submit | confirm
    visitor_hash: Mapped[str | None] = mapped_column(String(40))
    ua_class: Mapped[str | None] = mapped_column(String(10))
    channel: Mapped[str | None] = mapped_column(String(12))
    at: Mapped[datetime] = mapped_column(default=utcnow)

    __table_args__ = (Index("ix_link_events_link", "link_id", "kind", "at"),)
