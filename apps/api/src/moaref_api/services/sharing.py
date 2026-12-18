"""Sharing a job where people already are, through the services connected in Core's
integrations hub. Nothing is copied by hand.

- A member's own LinkedIn: their personal connection publishes a post with their personal link,
  so every click and every application is credited to them.
- The company's Telegram or Bale channel: the company's bot posts the job with a button that
  opens it in Moaref, where each employee gets a link of their own.

Resana Core v2 offers the company channels (``POST /connectors/{telegram|bale}/post``). A member's
own LinkedIn is not in v2 (it answers ``no_connection``): the tool answers
``service-not-connected`` there (docs/integration-requests.md, ADR 0020).
"""

from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.domain import links as link_rules
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.models.member import Member, ShareLink
from moaref_api.models.program import ReferableJob
from moaref_api.platform import Platform
from moaref_api.services import me
from moaref_api.services.common import today_tehran
from moaref_api.settings import get_settings

MEMBER_CHANNELS = ("linkedin",)
COMPANY_CHANNELS = ("telegram", "bale")
HOSTS = {
    "linkedin.com": "linkedin",
    "t.me": "telegram",
    "telegram.me": "telegram",
    "ble.ir": "bale",
    "instagram.com": "instagram",
    "wa.me": "whatsapp",
}
BUTTON = {"fa": "معرفی می‌کنم", "en": "I know someone"}
ANNOUNCE = {
    "fa": "«{company}» برای «{title}» نیرو می‌خواهد. کسی را می‌شناسید؟ معرفی کنید و پاداش بگیرید.",
    "en": "{company} is hiring: {title}. Know someone? Refer them and earn the reward.",
}


def channel_of(profile_url: str | None) -> str:
    """Where a person was found, from the address of their profile; ``copy`` when unknown."""
    host = (urlsplit(profile_url or "").hostname or "").lower().removeprefix("www.")
    return next((name for site, name in HOSTS.items() if host.endswith(site)), "copy")


def not_connected(what: str) -> Problem:
    return Problem(409, "service-not-connected", "This service is not connected yet", detail=what)


async def as_member(
    session: AsyncSession,
    platform: Platform,
    member: Member,
    link: ShareLink,
    job: ReferableJob,
    *,
    text: str | None = None,
) -> dict[str, Any]:
    """Publish the member's personal link on their own LinkedIn; once a day per link."""
    if not member.resana_user_id:
        raise not_connected("linkedin")
    url = me.link_url(link.code, "linkedin")
    words = (text or "").strip()[:1200] or link_rules.share_text(
        job_title=job.title,
        company=await me.company_name(platform, session, member.tenant_id),
        url=url,
        locale=member.language,
    )
    posted = await platform.integration_call(
        org_id=member.tenant_id,
        provider="linkedin",
        action="share",
        arguments={"text": words, "url": url, "title": job.title},
        idempotency_key=f"share:{link.id}:linkedin:{today_tehran().isoformat()}",
        user_id=member.resana_user_id,
    )
    if posted is None:
        raise not_connected("linkedin")
    audit(
        session,
        tenant_id=member.tenant_id,
        actor=member.resana_user_id,
        action="share_link.posted",
        target=link.id,
        details={"channel": "linkedin"},
    )
    return {"channel": "linkedin", "url": url, "post_url": posted.get("url")}


async def to_company_channel(
    session: AsyncSession,
    platform: Platform,
    *,
    tenant_id: str,
    actor_id: str,
    job: ReferableJob,
    provider: str,
    locale: str = "fa",
) -> dict[str, Any]:
    """The company's bot tells its channel that a job is open for referral; once a day."""
    settings = get_settings()
    origin = str(settings.web_url or settings.public_url).rstrip("/")
    lang = "en" if locale == "en" else "fa"
    sent = await platform.integration_call(
        org_id=tenant_id,
        provider=provider,
        action="post",
        arguments={
            "text": ANNOUNCE[lang].format(
                company=await me.company_name(platform, session, tenant_id), title=job.title
            ),
            "url": f"{origin}/jobs/{job.id}?s={provider}",
            "button_label": BUTTON[lang],
            "locale": lang,
        },
        idempotency_key=f"job-channel:{job.id}:{provider}:{today_tehran().isoformat()}",
    )
    if sent is None:
        raise not_connected(provider)
    audit(
        session,
        tenant_id=tenant_id,
        actor=actor_id,
        action="job.posted_to_channel",
        target=job.id,
        details={"channel": provider},
    )
    return {
        "channel": provider,
        "message_id": sent.get("external_ref"),
        "post_url": sent.get("url"),
    }
