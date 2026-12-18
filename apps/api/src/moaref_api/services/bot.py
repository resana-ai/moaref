"""Bale and Telegram bots (product doc §3 "bot and employee portal", §4 ``moaref-share``).

Each organisation connects its own bot at Resana Core; Core delivers the bot's updates to Moaref's
hook (:mod:`.messenger`), which runs this conversation and sends its reply back through Core. A
chat is bound to a member with a single-use ``/start <token>`` minted in the portal. Quick
referral is a short conversation kept for 30 minutes; when it expires nothing remains. Every
answer shows at most five jobs.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.db import SessionMaker, tenant_session
from moaref_api.domain import contacts
from moaref_api.errors import Problem
from moaref_api.models.member import ChannelLinkToken, Member
from moaref_api.models.program import ReferableJob
from moaref_api.platform import Platform
from moaref_api.ratelimit import Counters, KeyValue
from moaref_api.schemas.me import ShareLinkIn
from moaref_api.schemas.referrals import CandidateIn, DirectReferralIn
from moaref_api.services import intake, me
from moaref_api.services.common import now
from moaref_common.crypto import token_hash
from moaref_common.persian import normalize_text, to_persian_digits

CONVERSATION_SECONDS = 30 * 60
PAGE = 5
RELATIONSHIPS = {
    "former_colleague": "همکار سابق",
    "friend": "دوست",
    "classmate": "هم‌کلاسی",
    "family": "خانواده",
    "acquaintance": "آشنا",
    "other": "دیگر",
}
MENU = [
    [{"text": "آگهی‌ها", "data": "jobs:0"}, {"text": "معرفی سریع", "data": "refer"}],
    [{"text": "لینک من", "data": "links:0"}, {"text": "معرفی‌های من", "data": "mine"}],
    [{"text": "پاداش و امتیاز", "data": "rewards"}, {"text": "قوانین", "data": "terms"}],
]
COMMANDS = {
    "آگهی‌ها": "jobs:0",
    "/jobs": "jobs:0",
    "معرفی سریع": "refer",
    "/refer": "refer",
    "لینک من": "links:0",
    "/link": "links:0",
    "معرفی‌های من": "mine",
    "/mine": "mine",
    "پاداش و امتیاز": "rewards",
    "/rewards": "rewards",
    "قوانین": "terms",
    "/terms": "terms",
    "راهنما": "help",
    "/help": "help",
    "/stop": "stop",
}


def reply(text: str, buttons: list[list[dict[str, str]]] | None = None) -> dict[str, Any]:
    return {"text": text, "buttons": buttons or []}


def money_fa(amount_irr: int) -> str:
    return to_persian_digits(f"{amount_irr // 10:,}").replace(",", "٬") + " تومان"


async def _member_for_chat(
    sessionmaker: SessionMaker, tenant_id: str, channel: str, chat_id: str
) -> str | None:
    async with tenant_session(sessionmaker, tenant_id) as session:
        member_id: str | None = await session.scalar(
            select(Member.id).where(
                Member.channel_links[channel]["chat_id"].astext == chat_id,
                Member.status == "active",
            )
        )
    return member_id


async def _link_chat(
    sessionmaker: SessionMaker,
    tenant_id: str,
    connection_id: str,
    channel: str,
    chat_id: str,
    raw: str,
) -> dict[str, Any]:
    async with tenant_session(sessionmaker, tenant_id) as session:
        token = await session.scalar(
            select(ChannelLinkToken)
            .where(ChannelLinkToken.token_hash == token_hash(raw))
            .with_for_update()
        )
        if (
            token is None
            or token.used_at is not None
            or token.expires_at <= now()
            or token.channel != channel
        ):
            return reply(
                "این لینک اتصال معتبر نیست یا منقضی شده است. از پرتال «اتصال بات» را دوباره بزنید."
            )
        member = await session.get(Member, token.member_id)
        if member is None or member.status != "active":
            return reply("عضویت شما فعال نیست.")
        token.used_at = now()
        member.channel_links = {
            **(member.channel_links or {}),
            channel: {
                "chat_id": chat_id,
                "connection_id": connection_id,
                "linked_at": datetime.now(UTC).isoformat(),
            },
        }
        member.channels = sorted({*member.channels, channel})
        member.version += 1
    return reply(f"سلام {member.name}! بات به حساب شما در معرف وصل شد.", MENU)


async def handle(
    sessionmaker: SessionMaker,
    platform: Platform,
    kv: KeyValue,
    counters: Counters,
    *,
    tenant_id: str,
    connection_id: str,
    message: dict[str, Any],
) -> dict[str, Any]:
    """One message to the organisation's bot → the reply to send back (``{text, buttons}``).

    ``tenant_id`` and ``connection_id`` are the organisation and bot Core delivered it from: a
    ``/start`` token of another organisation does not link here, and a chat is matched to a
    member of this organisation only."""
    channel = str(message.get("channel") or "")
    chat_id = str(message.get("chat_id") or "")
    if channel not in {"bale", "telegram"} or not chat_id:
        raise Problem(422, "validation-error", "Invalid input", detail="channel and chat_id")
    text = normalize_text(str(message.get("text") or ""))
    data = str(message.get("callback") or "") or COMMANDS.get(text, "")
    contact = (message.get("contact") or {}).get("phone")
    if text.startswith("/start"):
        parts = text.split(maxsplit=1)
        return (
            await _link_chat(sessionmaker, tenant_id, connection_id, channel, chat_id, parts[1])
            if len(parts) == 2
            else reply("برای اتصال، از پرتال معرف «اتصال بات» را بزنید.")
        )
    member_id = await _member_for_chat(sessionmaker, tenant_id, channel, chat_id)
    if member_id is None:
        return reply("این گفت‌وگو به حساب معرف وصل نیست. از پرتال «اتصال بات» را بزنید.")
    return await _dispatch(
        sessionmaker,
        platform,
        kv,
        counters,
        tenant_id,
        member_id,
        channel=channel,
        chat_id=chat_id,
        data=data,
        text=text,
        contact=contact,
    )


async def _dispatch(
    sessionmaker: SessionMaker,
    platform: Platform,
    kv: KeyValue,
    counters: Counters,
    tenant_id: str,
    member_id: str,
    *,
    channel: str,
    chat_id: str,
    data: str,
    text: str,
    contact: str | None,
) -> dict[str, Any]:
    state_key = f"bot:{tenant_id}:{channel}:{chat_id}"
    state = await kv.get_json(state_key)
    async with tenant_session(sessionmaker, tenant_id) as session:
        member = await session.get(Member, member_id)
        if member is None:
            return reply("عضویت شما پیدا نشد.")
        if data == "stop":
            me.unlink_channel(member, channel)
            await kv.delete(state_key)
            return reply("اتصال بات قطع شد. هر وقت خواستید از پرتال دوباره وصل کنید.")
        if data.startswith("jobs:"):
            return await _jobs(session, member, int(data.split(":")[1]), action="refer")
        if data.startswith("links:"):
            return await _jobs(session, member, int(data.split(":")[1]), action="link")
        if data.startswith("link:"):
            try:
                link, job, _ = await me.get_or_create_link(
                    session, platform, member, ShareLinkIn(job_id=data[5:])
                )
            except Problem as exc:
                return _problem(exc)
            out = await me.link_out(session, platform, link, job)
            return reply(f"لینک شما برای «{job.title}»:\n{out.url}\n\n{out.share_text_fa}", MENU)
        if data == "mine":
            rows, _ = await me.my_referrals(
                session, member, coarse=None, job_id=None, limit=PAGE, cursor=None
            )
            if not rows:
                return reply("هنوز معرفی ثبت نکرده‌اید.", MENU)
            lines = [
                f"• {r.job.title} — {r.candidate_display_name or '…'}: "
                + _coarse_fa(r.coarse_status)
                for r in rows
            ]
            return reply("معرفی‌های اخیر شما:\n" + "\n".join(lines), MENU)
        if data == "rewards":
            summary = await me.my_rewards(session, member)
            pending = summary.totals.get("pending")
            paid = summary.totals.get("paid")
            return reply(
                f"امتیاز شما: {to_persian_digits(str(summary.points_total))}\n"
                f"پاداش در جریان: {money_fa(pending.amount) if pending else '۰'}\n"
                f"پرداخت‌شده: {money_fa(paid.amount) if paid else '۰'}",
                MENU,
            )
        if data == "terms":
            programs = await me.memberships(session, member)
            lines = [
                f"• {p.name}: {'پذیرفته‌اید' if p.accepted else 'نیاز به پذیرش'}" for p in programs
            ] or ["برنامه‌ی فعالی نیست."]
            return reply(
                "قوانین برنامه‌ها:\n" + "\n".join(lines) + "\nمتن کامل در پرتال معرف.", MENU
            )
        if data == "help":
            return reply(
                "از دکمه‌ها استفاده کنید: آگهی‌ها، معرفی سریع، لینک من، معرفی‌های من و پاداش.", MENU
            )
        if data == "refer" or data.startswith("refer:") or (state and state.get("flow") == "refer"):
            return await _refer(
                session, platform, kv, counters, member, state_key, state, data, text, contact
            )
    return reply("چه کاری انجام دهم؟", MENU)


def _coarse_fa(status: str) -> str:
    return {
        "pending_candidate": "در انتظار تأیید کاندید",
        "received": "دریافت شد",
        "in_review": "در حال بررسی",
        "interviewing": "مصاحبه",
        "hired": "استخدام شد",
        "closed": "بسته شد",
        "hidden": "—",
    }.get(status, status)


def _problem(exc: Problem) -> dict[str, Any]:
    messages = {
        "terms-not-accepted": "اول قوانین برنامه را در پرتال بپذیرید.",
        "member-inactive": "عضویت شما فعال نیست.",
        "job-not-referable": "این آگهی الان معرفی نمی‌پذیرد.",
        "already-referred": "این فرد قبلاً معرفی شده است؛ طبق قوانین اعتبار با اولین معرف است.",
        "candidate-not-referable": "امکان معرفی این شماره نیست.",
        "daily-referral-limit": "به سقف معرفی مستقیم امروز رسیده‌اید.",
        "relationship-required": "رابطه را انتخاب کنید.",
    }
    return reply(messages.get(exc.slug, "این کار انجام نشد."), MENU)


async def _jobs(
    session: AsyncSession, member: Member, offset: int, *, action: str
) -> dict[str, Any]:
    rows, _ = await me.jobs(session, member, limit=100)
    page = rows[offset : offset + PAGE]
    if not page:
        return reply("آگهی بازی برای معرفی نیست.", MENU)
    lines, buttons = [], []
    for job in page:
        reward = f" — پاداش {money_fa(job.reward.amount)}" if job.reward else ""
        campaign = f" (کمپین {job.campaign.name})" if job.campaign else ""
        lines.append(f"• {job.title}{' — ' + job.city if job.city else ''}{reward}{campaign}")
        target = f"link:{job.job_id}" if action == "link" else f"refer:job:{job.job_id}"
        buttons.append([{"text": job.title, "data": target}])
    if offset + PAGE < len(rows):
        buttons.append(
            [
                {
                    "text": "بیشتر",
                    "data": f"{'links' if action == 'link' else 'jobs'}:{offset + PAGE}",
                }
            ]
        )
    title = "برای کدام آگهی لینک می‌خواهید؟" if action == "link" else "آگهی‌های قابل معرفی:"
    return reply(title + "\n" + "\n".join(lines), buttons)


async def _refer(
    session: AsyncSession,
    platform: Platform,
    kv: KeyValue,
    counters: Counters,
    member: Member,
    state_key: str,
    state: dict[str, Any] | None,
    data: str,
    text: str,
    contact: str | None,
) -> dict[str, Any]:
    """job → name → mobile (typed or a contact card) → relationship → preview → send."""
    state = dict(state or {"flow": "refer", "step": "job"})
    if data == "refer":
        state = {"flow": "refer", "step": "job"}
    if data == "refer:cancel":
        await kv.delete(state_key)
        return reply("معرفی لغو شد؛ چیزی ذخیره نشد.", MENU)
    if data.startswith("refer:job:"):
        job = await session.get(ReferableJob, data.removeprefix("refer:job:"))
        if job is None:
            return reply("این آگهی پیدا نشد.", MENU)
        try:
            await intake.ensure_can_refer(session, member, job, direct=True)
        except Problem as exc:
            return _problem(exc)
        state.update(step="name", job_id=job.id, job_title=job.title)
        await kv.set_json(state_key, state, 1800)
        return reply(
            f"معرفی برای «{job.title}». نام و نام خانوادگی دوستتان را بنویسید:", [[_cancel()]]
        )
    step = state.get("step")
    if step == "job":
        await kv.set_json(state_key, state, 1800)
        return await _jobs(session, member, 0, action="refer")
    if step == "name" and text and not data:
        name = contacts.normalize_name(text)
        if not contacts.valid_name(name):
            return reply("نام معتبر نیست؛ دوباره بنویسید:", [[_cancel()]])
        state.update(step="mobile", name=name)
        await kv.set_json(state_key, state, 1800)
        return reply("شماره موبایل او را بنویسید یا کارت تماسش را بفرستید:", [[_cancel()]])
    if step == "mobile" and (contact or (text and not data)):
        mobile = contacts.normalize_mobile(contact or text)
        if mobile is None:
            return reply("شماره معتبر نیست؛ دوباره بفرستید:", [[_cancel()]])
        state.update(step="relationship", mobile=mobile)
        await kv.set_json(state_key, state, 1800)
        buttons = [
            [{"text": label, "data": f"refer:rel:{key}"}] for key, label in RELATIONSHIPS.items()
        ]
        return reply("رابطه‌ی شما با او چیست؟", [*buttons, [_cancel()]])
    if step == "relationship" and data.startswith("refer:rel:"):
        kind = data.removeprefix("refer:rel:")
        if kind not in RELATIONSHIPS:
            return reply("یکی از گزینه‌ها را انتخاب کنید.")
        state.update(step="confirm", relationship=kind)
        await kv.set_json(state_key, state, 1800)
        company = await me.company_name(platform, session, member.tenant_id)
        preview = (
            f"پیامکی که برای {state['name']} ({contacts.mask_mobile(state['mobile'])}) می‌رود:\n"
            f"«{member.name} شما را برای «{state['job_title']}» در {company} معرفی کرده است. "
            "برای دیدن و تأیید، روی لینک بزنید.»\n\n"
            "اطلاعات تا تأیید خود کاندید به منابع انسانی نمی‌رسد."
        )
        return reply(preview, [[{"text": "ارسال", "data": "refer:send"}, _cancel()]])
    if step == "confirm" and data == "refer:send":
        try:
            result = await intake.direct_referral(
                session,
                platform,
                counters,
                member,
                DirectReferralIn(
                    job_id=state["job_id"],
                    candidate=CandidateIn(name=state["name"], mobile=state["mobile"]),
                    relationship=state["relationship"],
                ),
                mode="direct",
                actor_id=member.resana_user_id or member.id,
            )
        except Problem as exc:
            await kv.delete(state_key)
            return _problem(exc)
        await kv.delete(state_key)
        remaining = to_persian_digits(str(result.daily_direct_remaining))
        return reply(
            f"دعوت برای {result.candidate['display_name']} فرستاده شد. "
            f"تا تأیید او چیزی به منابع انسانی نمی‌رسد. سهمیه‌ی باقی‌مانده‌ی امروز: {remaining}",
            MENU,
        )
    return reply("ادامه‌ی معرفی:", [[_cancel()]])


def _cancel() -> dict[str, str]:
    return {"text": "لغو", "data": "refer:cancel"}
