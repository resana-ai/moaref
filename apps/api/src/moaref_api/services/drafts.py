"""Drafts of the texts people send: share messages for an employee's link and a campaign's
announcement (product doc §7, ADR 0015).

The facts come from Moaref's own records, never from the caller. Core's AI layer may draft from
them; every draft passes the rules of :mod:`moaref_api.domain.copy` or is dropped, and the
ready-made text fills any gap. Nothing is sent or saved here: the employee copies a message, HR
edits the announcement and saves it on the campaign.
"""

from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.ai import (
    AI_DRAFTS,
    CAMPAIGN_ANNOUNCEMENT,
    SHARE_MESSAGE,
    AiUnavailable,
    Drafts,
    Reason,
)
from moaref_api.domain import copy
from moaref_api.models.member import ShareLink
from moaref_api.models.program import Campaign, ReferableJob
from moaref_api.platform import Platform
from moaref_api.schemas.drafts import AnnouncementDraftOut, ShareDraftsOut, ShareOptionOut
from moaref_api.services.common import TEHRAN, get_or_404
from moaref_api.services.me import company_name, link_url

type Tone = Literal["friendly", "professional"]


async def share_messages(
    session: AsyncSession,
    platform: Platform,
    drafts: Drafts,
    link: ShareLink,
    *,
    locale: copy.Locale,
) -> ShareDraftsOut:
    job = await get_or_404(session, ReferableJob, link.job_id)
    org_id, title = link.tenant_id, job.title
    company = await company_name(platform, session, org_id)
    url = link_url(link.code)
    ready = copy.share_templates(
        title=title, company=company, city=job.city, remote=job.remote, locale=locale
    )
    facts = {
        "title": title,
        "company": company,
        "city": job.city,
        "remote": job.remote,
        "department": job.department,
        "summary": job.summary,
    }
    await session.commit()  # nothing more to read: no connection waits on the model
    known = [value for value in facts.values() if isinstance(value, str) and value]
    reason: Reason | None = None
    version: str | None = None
    written: dict[str, str] = {}
    try:
        output, version = await drafts.run(SHARE_MESSAGE, facts=facts, locale=locale, org_id=org_id)
    except AiUnavailable as exc:
        reason = exc.reason
    else:
        for option in output.options:
            text = option.text.strip()
            if option.tone in written or copy.problems(
                text, facts=known, limit=copy.SHARE_MAX, must_name=title
            ):
                continue
            written[option.tone] = text
        if len(written) < len(ready):  # what a rule dropped (or the model left out) is ready-made
            reason = "rules"
    options = [
        ShareOptionOut(
            tone=tone,
            text=written.get(tone, text),
            source="ai" if tone in written else "template",
        )
        for tone, text in ready
    ]
    AI_DRAFTS.labels(SHARE_MESSAGE.id, "ai" if written else "template").inc()
    return ShareDraftsOut(
        url=url,
        options=options,
        reason=reason,
        prompt_version=version if written else None,
    )


async def campaign_announcement(
    session: AsyncSession,
    drafts: Drafts,
    campaign: Campaign,
    *,
    locale: copy.Locale,
    tone: Tone,
) -> AnnouncementDraftOut:
    titles = list(
        (
            await session.scalars(
                select(ReferableJob.title)
                .where(ReferableJob.id.in_(campaign.job_ids))
                .order_by(ReferableJob.title)
            )
        ).all()
    )
    org_id = campaign.tenant_id
    starts = copy.day_text(campaign.starts_at.astimezone(TEHRAN).date(), locale)
    ends = copy.day_text(campaign.ends_at.astimezone(TEHRAN).date(), locale)
    change = copy.reward_change(campaign.multiplier, campaign.bonus_irr, locale)
    ready = copy.announcement_template(
        name=campaign.name, starts=starts, ends=ends, change=change, titles=titles, locale=locale
    )
    facts = {
        "name": campaign.name,
        "starts": starts,
        "ends": ends,
        "reward_change": change,
        "jobs": titles,
        "tone": tone,
    }
    await session.commit()  # nothing more to read: no connection waits on the model
    known = [str(facts["name"]), starts, ends, change, *titles]
    try:
        output, version = await drafts.run(
            CAMPAIGN_ANNOUNCEMENT, facts=facts, locale=locale, org_id=org_id
        )
    except AiUnavailable as exc:
        AI_DRAFTS.labels(CAMPAIGN_ANNOUNCEMENT.id, "template").inc()
        return AnnouncementDraftOut(text=ready, source="template", reason=exc.reason)
    text = output.text.strip()
    if copy.problems(text, facts=known, limit=copy.ANNOUNCEMENT_MAX):
        AI_DRAFTS.labels(CAMPAIGN_ANNOUNCEMENT.id, "template").inc()
        return AnnouncementDraftOut(text=ready, source="template", reason="rules")
    AI_DRAFTS.labels(CAMPAIGN_ANNOUNCEMENT.id, "ai").inc()
    return AnnouncementDraftOut(text=text, source="ai", prompt_version=version)
