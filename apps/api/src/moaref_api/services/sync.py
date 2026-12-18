"""Delivering confirmed referrals to the organisation's destination and reading their status back
(product doc §3 "sync with the ATS", §4 ``moaref-sync``).

Destinations: ``kadr`` and ``core`` (an application in Resana's shared pipeline, with the
candidate's grant), ``webhook`` (signed JSON), ``email`` (one email per referral through Core
``comms``), ``csv`` (periodic files HR downloads) and ``none`` (the built-in board).

Each connection has its own outbox (:class:`Delivery`): retried with exponential backoff for 24
hours, then ``failed`` with an alert to HR. A candidate who withdraws stops every further delivery
and the destination is told.
"""

import csv
import hashlib
import io
import ipaddress
import json
import secrets
from datetime import datetime, timedelta
from typing import Any, NoReturn
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.domain import contacts
from moaref_api.domain import links as link_rules
from moaref_api.domain import referrals as rules
from moaref_api.domain.csv_import import Parsed, RowError, error_file, parse_statuses
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit, emit
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.ops import AtsConnection, Delivery, ExportJob, ImportJob
from moaref_api.models.program import OrgSettings, ReferableJob
from moaref_api.models.referral import Referral
from moaref_api.platform import JobNotOpen, Platform
from moaref_api.platform.models import Notification, Recipient
from moaref_api.services import jobs as job_service
from moaref_api.services import review
from moaref_api.services.common import (
    TEHRAN,
    get_or_404,
    now,
    org_settings,
    seal,
    unseal,
    unseal_text,
)
from moaref_api.services.notify import queue
from moaref_api.services.tombstones import open_tenant
from moaref_api.settings import get_settings
from moaref_common.persian import normalize_text

KINDS = ("kadr", "core", "webhook", "email", "csv", "none")
RETRY_FOR = timedelta(hours=24)
INTERNAL_DELIVERY = "moaref-int.delivery.requested"
CSV_FILE_DAYS = 30

# Stage names a destination may send, normalised (lower-case, Persian letters unified).
DEFAULT_STAGE_MAP: dict[str, str] = {
    "submitted": "submitted",
    "new": "submitted",
    "applied": "submitted",
    "received": "submitted",
    "screening": "in_review",
    "review": "in_review",
    "in_review": "in_review",
    "phone_screen": "in_review",
    "interview": "interviewing",
    "interviewing": "interviewing",
    "assessment": "interviewing",
    "offer": "offer",
    "offered": "offer",
    "booked": "interviewing",  # Fori: a group interview or trial shift is booked
    "interviewed": "interviewing",
    "hired": "hired",
    "rejected": "not_selected",
    "not_selected": "not_selected",
    "withdrawn": "withdrawn",
    "دریافت": "submitted",
    "بررسی": "in_review",
    "مصاحبه": "interviewing",
    "پیشنهاد": "offer",
    "استخدام": "hired",
    "رد": "not_selected",
    "انصراف": "withdrawn",
}


_http: httpx.AsyncClient | None = None


def http_client() -> httpx.AsyncClient:
    """One pooled client per process for outbound webhooks (10 s, no redirects)."""
    global _http  # one connection pool per process
    if _http is None or _http.is_closed:
        _http = httpx.AsyncClient(timeout=10.0, follow_redirects=False)
    return _http


def stage_key(stage: str) -> str:
    return normalize_text(stage).casefold().strip().replace(" ", "_").replace("-", "_")


def map_stage(connection: AtsConnection | None, stage: str) -> tuple[str, bool]:
    """Destination stage → Moaref status; an unknown stage lands on ``in_review`` and is
    reported to HR, never silently dropped."""
    key = stage_key(stage)
    custom = {
        stage_key(k): v
        for k, v in ((connection.status_mapping if connection else {}) or {}).items()
    }
    target = custom.get(key) or DEFAULT_STAGE_MAP.get(key)
    if target in {s.value for s in rules.Status} - {s.value for s in rules.UNCONFIRMED}:
        return str(target), True
    return "in_review", False


def backoff(attempts: int) -> timedelta:
    """1, 2, 4 … minutes, capped at two hours between attempts."""
    return timedelta(seconds=min(60 * 2 ** max(attempts - 1, 0), 7200))


def validate_endpoint(url: str) -> str:
    """HTTPS to a public host; plain HTTP and private addresses only in dev and test."""
    try:
        parts = urlsplit(url)
    except ValueError:  # an unbalanced "[" or a host NFKC turns into a path
        raise Problem(
            422, "validation-error", "Invalid input", detail="endpoint must be https"
        ) from None
    strict = get_settings().env in {"staging", "prod"}
    if parts.scheme not in ({"https"} if strict else {"https", "http"}) or not parts.hostname:
        raise Problem(422, "validation-error", "Invalid input", detail="endpoint must be https")
    if strict:
        host = parts.hostname
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if host == "localhost" or (
            address is not None
            and (address.is_private or address.is_loopback or address.is_link_local)
        ):
            raise Problem(422, "validation-error", "Invalid input", detail="private endpoint")
    return url


def connection_out(connection: AtsConnection, *, pending: int = 0) -> dict[str, Any]:
    return {
        "id": connection.id,
        "name": connection.name,
        "kind": connection.kind,
        "endpoint": connection.endpoint,
        "email_to": connection.email_to,
        "status_mapping": connection.status_mapping,
        "schedule": connection.schedule,
        "health": connection.health,
        "last_error": connection.last_error,
        "last_success_at": connection.last_success_at,
        "has_secret": connection.secret_enc is not None,
        "inbound_url": f"{get_settings().public_url}".rstrip("/")
        + f"/api/v1/sync/{connection.id}/status",
        "pending_deliveries": pending,
        "version": connection.version,
        "created_at": connection.created_at,
    }


async def pending_count(session: AsyncSession, connection_id: str) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Delivery)
            .where(Delivery.connection_id == connection_id, Delivery.status == "pending")
        )
        or 0
    )


async def create_connection(
    session: AsyncSession, actor: Actor, data: dict[str, Any]
) -> tuple[AtsConnection, str | None]:
    """Returns the connection and, for webhooks, its signing secret (shown once)."""
    kind = data["kind"]
    if kind == "webhook":
        validate_endpoint(str(data.get("endpoint") or ""))
    if kind == "email" and not contacts.normalize_email(data.get("email_to")):
        raise Problem(422, "validation-error", "Invalid input", detail="email_to")
    if kind == "csv" and data.get("schedule") not in {"daily", "weekly"}:
        data["schedule"] = "daily"
    raw_secret = secrets.token_urlsafe(32)
    connection = AtsConnection(
        id=new_id("atc"),
        tenant_id=actor.org_id,
        name=data["name"],
        kind=kind,
        endpoint=data.get("endpoint"),
        email_to=contacts.normalize_email(data.get("email_to")),
        status_mapping=data.get("status_mapping") or {},
        schedule=data.get("schedule"),
        secret_enc=seal(actor.org_id, raw_secret),
        health="unknown",
    )
    session.add(connection)
    if data.get("make_default"):
        settings = await org_settings(session, actor.org_id)
        settings.default_ats_connection_id = connection.id
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="ats.create",
        target=connection.id,
        details={"kind": kind},
    )
    return connection, raw_secret


def patch_connection(connection: AtsConnection, data: dict[str, Any]) -> None:
    for key in ("name", "endpoint", "email_to", "status_mapping", "schedule"):
        if data.get(key) is not None:
            if key == "endpoint":
                validate_endpoint(str(data[key]))
            setattr(connection, key, data[key])
    connection.version += 1


async def rotate_secret(session: AsyncSession, actor: Actor, connection: AtsConnection) -> str:
    raw = secrets.token_urlsafe(32)
    connection.secret_enc = seal(connection.tenant_id, raw)
    connection.version += 1
    audit(
        session,
        tenant_id=connection.tenant_id,
        actor=actor.user_id,
        action="ats.rotate_secret",
        target=connection.id,
    )
    return raw


async def delete_connection(
    session: AsyncSession,
    actor: Actor,
    connection: AtsConnection,
    *,
    pending: str,
    move_to: str | None,
) -> int:
    """Pending deliveries are cancelled or moved to another connection, never dropped silently."""
    rows = (
        await session.scalars(
            select(Delivery).where(
                Delivery.connection_id == connection.id, Delivery.status == "pending"
            )
        )
    ).all()
    target = (
        await get_or_404(session, AtsConnection, move_to) if pending == "move" and move_to else None
    )
    for delivery in rows:
        if target is not None:
            delivery.connection_id = target.id
            delivery.next_attempt_at = now()
        else:
            delivery.status = "cancelled"
    settings = await session.get(OrgSettings, connection.tenant_id)
    if settings is not None and settings.default_ats_connection_id == connection.id:
        settings.default_ats_connection_id = target.id if target else None
    for job in (
        await session.scalars(
            select(ReferableJob).where(ReferableJob.ats_connection_id == connection.id)
        )
    ).all():
        job.ats_connection_id = target.id if target else None
    await session.delete(connection)
    audit(
        session,
        tenant_id=connection.tenant_id,
        actor=actor.user_id,
        action="ats.delete",
        target=connection.id,
        details={"pending": len(rows), "moved_to": target.id if target else None},
    )
    return len(rows)


# --- outbound -----------------------------------------------------------------------------


async def destination_for(session: AsyncSession, job: ReferableJob) -> AtsConnection | None:
    """The job's own destination, else the organisation's default."""
    if job.ats_connection_id:
        return await session.get(AtsConnection, job.ats_connection_id)
    settings = await session.get(OrgSettings, job.tenant_id)
    if settings is not None and settings.default_ats_connection_id:
        return await session.get(AtsConnection, settings.default_ats_connection_id)
    return None


async def enqueue(
    session: AsyncSession, referral: Referral, job: ReferableJob, *, kind: str, force: bool = False
) -> Delivery | None:
    connection = await destination_for(session, job)
    if connection is None or connection.kind == "none":
        referral.ats = {"kind": "none", "state": "board", "synced_at": None}
        return None
    if not force:
        existing = await session.scalar(
            select(Delivery).where(
                Delivery.referral_id == referral.id,
                Delivery.connection_id == connection.id,
                Delivery.kind == kind,
                Delivery.status.in_(("pending", "delivered")),
            )
        )
        if existing is not None:
            return existing
    delivery = Delivery(
        id=new_id("dlv"),
        tenant_id=referral.tenant_id,
        referral_id=referral.id,
        connection_id=connection.id,
        kind=kind,
        next_attempt_at=now(),
        status="pending",
        created_at=now(),
    )
    session.add(delivery)
    if kind == "create":
        referral.ats = {
            **(referral.ats or {}),
            "connection_id": connection.id,
            "kind": connection.kind,
            "state": "pending",
            "synced_at": None,
        }
    if connection.kind != "csv":
        emit(
            session,
            type=INTERNAL_DELIVERY,
            subject=delivery.id,
            data={"delivery_id": delivery.id},
            tenant_id=referral.tenant_id,
        )
    return delivery


async def withdraw(session: AsyncSession, referral: Referral) -> None:
    """Stop pending deliveries; tell destinations that already received the referral."""
    deliveries = (
        await session.scalars(select(Delivery).where(Delivery.referral_id == referral.id))
    ).all()
    delivered_to = set()
    for delivery in deliveries:
        if delivery.status == "pending":
            delivery.status = "cancelled"
        elif delivery.status == "delivered" and delivery.kind == "create":
            delivered_to.add(delivery.connection_id)
    for connection_id in delivered_to:
        connection = await session.get(AtsConnection, connection_id)
        if connection is None or connection.kind in {"csv", "none"}:
            continue
        withdrawal = Delivery(
            id=new_id("dlv"),
            tenant_id=referral.tenant_id,
            referral_id=referral.id,
            connection_id=connection_id,
            kind="withdraw",
            next_attempt_at=now(),
            status="pending",
            created_at=now(),
        )
        session.add(withdrawal)
        emit(
            session,
            type=INTERNAL_DELIVERY,
            subject=withdrawal.id,
            data={"delivery_id": withdrawal.id},
            tenant_id=referral.tenant_id,
        )
    if referral.ats:
        referral.ats = {**referral.ats, "withdrawn": True}


async def payload(
    session: AsyncSession, platform: Platform, delivery: Delivery, referral: Referral
) -> dict[str, Any]:
    """What the destination receives: the referral the candidate agreed to share, and no more."""
    if delivery.kind == "withdraw":
        return {
            "type": "moaref.referral.withdrawn",
            "delivery_id": delivery.id,
            "referral_id": referral.id,
            "external_ref": (referral.ats or {}).get("external_ref"),
            "withdrawn_at": now().isoformat(),
        }
    job = await get_or_404(session, ReferableJob, referral.job_id)
    member = await get_or_404(session, Member, referral.referrer_member_id)
    candidate = unseal(referral.tenant_id, referral.candidate_enc) or {}
    resume_url = (
        await platform.file_url(referral.resume_file_id, ttl_seconds=900)
        if referral.resume_file_id
        else None
    )
    return {
        "type": "moaref.referral.delivery",
        "delivery_id": delivery.id,
        "referral": {
            "id": referral.id,
            "mode": referral.mode,
            "referred_at": referral.referred_at.isoformat(),
            "confirmed_at": referral.confirmed_at.isoformat() if referral.confirmed_at else None,
            "relationship": (referral.relationship or {}).get("kind"),
            "endorsement": unseal_text(referral.tenant_id, referral.endorsement_enc),
            "status_url": f"{str(get_settings().public_url).rstrip('/')}/referrals/{referral.id}",
        },
        "job": {
            "id": job.id,
            "external_ref": job.external_ref,
            "title": job.title,
            "department": job.department,
        },
        "candidate": {
            "name": candidate.get("name"),
            "mobile": candidate.get("mobile"),
            "email": candidate.get("email"),
            "resume_url": resume_url,
            "resume_url_expires_in": 900 if resume_url else None,
        },
        "referrer": {
            "name": member.name,
            "employee_code": member.employee_code,
            "department": member.department,
        },
        "consent": {"grant_id": (referral.consent or {}).get("grant_id")},
    }


async def _send_webhook(
    http: httpx.AsyncClient, connection: AtsConnection, delivery: Delivery, body: bytes
) -> tuple[int, str | None]:
    secret = unseal_text(connection.tenant_id, connection.secret_enc) or ""
    signature = link_rules.sign(secret, body)
    response = await http.post(
        str(connection.endpoint),
        content=body,
        headers={
            "Content-Type": "application/json",
            "Resana-Signature": signature,
            "X-Moaref-Signature": signature,
            "Resana-Event-Id": delivery.id,
            "Idempotency-Key": delivery.id,
            "User-Agent": "Moaref-Sync/1",
        },
    )
    external_ref = None
    if response.is_success and response.content:
        try:
            parsed = response.json()
            if isinstance(parsed, dict):
                ref = parsed.get("external_ref") or parsed.get("id")
                external_ref = str(ref) if ref else None
        except ValueError:
            pass
    return response.status_code, external_ref


async def deliver(
    session: AsyncSession, platform: Platform, http: httpx.AsyncClient, delivery: Delivery
) -> str:
    """One attempt; the row is locked by the caller. Returns the new delivery status."""
    referral = await session.get(Referral, delivery.referral_id)
    connection = await session.get(AtsConnection, delivery.connection_id)
    if referral is None or connection is None:
        delivery.status = "cancelled"
        return delivery.status
    if delivery.kind == "create" and (
        referral.status == rules.Status.WITHDRAWN.value or (referral.ats or {}).get("withdrawn")
    ):
        delivery.status = "cancelled"
        return delivery.status
    delivery.attempts += 1
    external_ref: str | None = None
    try:
        match connection.kind:
            case "webhook":
                body = json.dumps(
                    await payload(session, platform, delivery, referral), ensure_ascii=False
                ).encode()
                status, external_ref = await _send_webhook(http, connection, delivery, body)
                delivery.last_http_status = status
                if not 200 <= status < 300:
                    _fail(f"HTTP {status}")
            case "email":
                data = await payload(session, platform, delivery, referral)
                data["resume_file_id"] = referral.resume_file_id
                await platform.notify(
                    Notification(
                        recipient=Recipient(email=connection.email_to),
                        template=(
                            "moaref.ats_withdrawn_email"
                            if delivery.kind == "withdraw"
                            else "moaref.ats_referral_email"
                        ),
                        data=data,
                        channels=["email"],
                        org_id=connection.tenant_id,
                        respect_quiet_hours=False,
                        idempotency_key=delivery.id,
                    )
                )
            case "core" | "kadr":
                if delivery.kind == "create":
                    job = await get_or_404(session, ReferableJob, referral.job_id)
                    grant = (referral.consent or {}).get("grant_id")
                    if not referral.candidate_resana_user_id or not grant:
                        _fail("candidate grant missing")
                    external_ref = await platform.create_application(
                        org_id=connection.tenant_id,
                        job_ref=job.external_ref or job.id,
                        candidate_user_id=referral.candidate_resana_user_id,
                        grant_id=str(grant),
                        source="moaref",
                    )
            case _:
                pass
    except JobNotOpen:
        # the board no longer takes applications for the job: retrying cannot help
        delivery.status, delivery.last_error = "failed", "job_not_open"
        referral.ats = {
            **(referral.ats or {}),
            "connection_id": connection.id,
            "kind": connection.kind,
            "state": "job_closed",
        }
        closed = await session.get(ReferableJob, referral.job_id)
        if closed is not None:
            await job_service.close_on_board(session, closed)
        return delivery.status
    except (DeliveryError, httpx.HTTPError, Problem) as exc:
        delivery.last_error = str(exc)[:500]
        connection.last_error = delivery.last_error
        if now() - delivery.created_at >= RETRY_FOR:
            delivery.status = "failed"
            if delivery.kind == "create":
                referral.ats = {**(referral.ats or {}), "state": "failed"}
            if not delivery.alerted:
                delivery.alerted = True
                queue(
                    session,
                    tenant_id=connection.tenant_id,
                    template="moaref.delivery_failed",
                    recipient="role",
                    ref="org:hr",
                    channels=["in_app", "email"],
                    data={"connection_id": connection.id, "referral_id": referral.id},
                    key=f"delivery_failed:{connection.id}:{now().date()}",
                )
        else:
            delivery.next_attempt_at = now() + backoff(delivery.attempts)
        return delivery.status
    delivery.status, delivery.delivered_at, delivery.last_error = "delivered", now(), None
    connection.last_success_at, connection.last_error = now(), None
    if delivery.kind == "create":
        referral.ats = {
            **(referral.ats or {}),
            "connection_id": connection.id,
            "kind": connection.kind,
            "state": "delivered",
            "synced_at": now().isoformat(),
            **({"external_ref": external_ref} if external_ref else {}),
        }
    return delivery.status


class DeliveryError(Exception):
    pass


def _fail(message: str) -> NoReturn:
    raise DeliveryError(message)


async def process_due(
    session: AsyncSession, platform: Platform, http: httpx.AsyncClient, *, limit: int = 50
) -> int:
    """Worker loop (system session): attempt every delivery that is due."""
    rows = (
        await session.scalars(
            select(Delivery)
            .join(AtsConnection, AtsConnection.id == Delivery.connection_id)
            .where(
                Delivery.status == "pending",
                Delivery.next_attempt_at <= now(),
                AtsConnection.kind != "csv",
            )
            .order_by(Delivery.next_attempt_at)
            .limit(limit)
            .with_for_update(of=Delivery, skip_locked=True)
        )
    ).all()
    for delivery in rows:
        await deliver(session, platform, http, delivery)
    return len(rows)


async def retry(session: AsyncSession, actor: Actor, delivery: Delivery) -> Delivery:
    if delivery.status == "delivered":
        raise Problem(409, "conflict", "Already delivered")
    delivery.status, delivery.next_attempt_at, delivery.alerted = "pending", now(), False
    delivery.created_at = now()  # a manual retry gets a fresh 24-hour window
    emit(
        session,
        type=INTERNAL_DELIVERY,
        subject=delivery.id,
        data={"delivery_id": delivery.id},
        tenant_id=delivery.tenant_id,
    )
    audit(
        session,
        tenant_id=delivery.tenant_id,
        actor=actor.user_id,
        action="ats.delivery_retry",
        target=delivery.id,
    )
    return delivery


def delivery_out(delivery: Delivery) -> dict[str, Any]:
    """No personal data: ids, attempts and outcomes only."""
    return {
        "id": delivery.id,
        "referral_id": delivery.referral_id,
        "kind": delivery.kind,
        "status": delivery.status,
        "attempts": delivery.attempts,
        "last_http_status": delivery.last_http_status,
        "last_error": delivery.last_error,
        "next_attempt_at": delivery.next_attempt_at,
        "delivered_at": delivery.delivered_at,
        "created_at": delivery.created_at,
    }


async def test_connection(
    platform: Platform, http: httpx.AsyncClient, connection: AtsConnection
) -> dict[str, Any]:
    """A sample payload with made-up data; the destination's answer is shown to HR."""
    sample = {
        "type": "moaref.referral.test",
        "delivery_id": "dlv_test",
        "referral": {"id": "ref_test", "mode": "link", "relationship": "former_colleague"},
        "job": {"id": "rjob_test", "external_ref": None, "title": "نمونه: برنامه‌نویس اندروید"},
        "candidate": {"name": "سینا نمونه", "mobile": "+989120000000", "email": None},
        "referrer": {"name": "رضا نمونه", "employee_code": "0000"},
    }
    body = json.dumps(sample, ensure_ascii=False).encode()
    result: dict[str, Any] = {"kind": connection.kind, "ok": True, "sample": sample}
    if connection.kind == "webhook":
        secret = unseal_text(connection.tenant_id, connection.secret_enc) or ""
        try:
            response = await http.post(
                str(connection.endpoint),
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "Resana-Signature": link_rules.sign(secret, body),
                    "Resana-Event-Id": "dlv_test",
                },
            )
            result.update(
                ok=response.is_success,
                http_status=response.status_code,
                response_excerpt=response.text[:300],
            )
        except httpx.HTTPError as exc:
            result.update(ok=False, error=str(exc)[:300])
    elif connection.kind == "email":
        await platform.notify(
            Notification(
                recipient=Recipient(email=connection.email_to),
                template="moaref.ats_test_email",
                data=sample,
                channels=["email"],
                org_id=connection.tenant_id,
                respect_quiet_hours=False,
            )
        )
    result["inbound_signature_example"] = signature_examples()
    return result


def signature_examples() -> dict[str, str]:
    """How an ATS signs status updates it sends to ``POST /v1/sync/{connection_id}/status``."""
    return {
        "header": "Resana-Signature: t=<unix-seconds>,v1=<hex(hmac_sha256(secret, f'{t}.{body}'))>",
        "python": (
            "import hmac, hashlib, time\n"
            "t = str(int(time.time()))\n"
            "v1 = hmac.new(secret.encode(), f'{t}.'.encode() + body, hashlib.sha256).hexdigest()\n"
            "headers = {'Resana-Signature': f't={t},v1={v1}'}"
        ),
        "node": (
            "const t = Math.floor(Date.now() / 1000);\n"
            "const v1 = crypto.createHmac('sha256', secret).update(`${t}.` + body).digest('hex');\n"
            "headers['Resana-Signature'] = `t=${t},v1=${v1}`;"
        ),
        "curl": (
            't=$(date +%s); v1=$(printf \'%s.%s\' "$t" "$BODY" | '
            "openssl dgst -sha256 -hmac \"$SECRET\" | cut -d' ' -f2)"
        ),
    }


# --- inbound ------------------------------------------------------------------------------


async def find_referral(
    session: AsyncSession, *, referral_id: str | None, external_ref: str | None
) -> Referral | None:
    if referral_id:
        return await session.get(Referral, referral_id)
    if external_ref:
        return await session.scalar(
            select(Referral).where(Referral.ats["external_ref"].astext == external_ref).limit(1)
        )
    return None


async def apply_external(
    session: AsyncSession,
    connection: AtsConnection | None,
    referral: Referral,
    stage: str,
    *,
    source: str,
    at_date: str | None = None,
) -> dict[str, Any]:
    """Map and apply a destination's stage; impossible moves are reported, not forced."""
    target, known = map_stage(connection, stage)
    result: dict[str, Any] = {
        "referral_id": referral.id,
        "stage": stage,
        "status": target,
        "known": known,
    }
    if referral.status in rules.UNCONFIRMED:
        return {**result, "applied": False, "reason": "not_confirmed"}
    if target == referral.status:
        return {**result, "applied": False, "reason": "unchanged"}
    hire_date = None
    if target == "hired" and at_date:
        try:
            parsed = datetime.fromisoformat(at_date)
            hire_date = (parsed.astimezone(TEHRAN) if parsed.tzinfo else parsed).date()
        except ValueError:
            hire_date = None
    try:
        await review.apply_status(
            session,
            referral,
            target,
            source="ats",
            actor_id=source,
            hire_date=hire_date,
            eligibility_source="ats",
        )
    except Problem as exc:
        referral.ats = {**(referral.ats or {}), "attention": f"impossible:{stage}"[:60]}
        return {**result, "applied": False, "reason": exc.slug}
    referral.ats = {
        **(referral.ats or {}),
        "synced_at": now().isoformat(),
        "last_stage": stage[:60],
        **({"attention": f"unknown_stage:{stage}"[:60]} if not known else {}),
    }
    if not known:
        queue(
            session,
            tenant_id=referral.tenant_id,
            template="moaref.unknown_stage",
            recipient="role",
            ref="org:hr",
            channels=["in_app"],
            data={
                "referral_id": referral.id,
                "connection_id": connection.id if connection else None,
            },
            key=f"unknown_stage:{referral.id}:{stage_key(stage)}",
        )
    return {**result, "applied": True}


async def inbound_status(
    session: AsyncSession, connection: AtsConnection, body: bytes, signature: str | None
) -> dict[str, Any]:
    """``POST /v1/sync/{connection_id}/status``: HMAC over ``t.body`` within 5 minutes."""
    secret = unseal_text(connection.tenant_id, connection.secret_enc) or ""
    if not secret or not link_rules.verify(secret, signature, body):
        raise Problem(401, "ats-signature-invalid", "Invalid or expired signature")
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise Problem(422, "validation-error", "Invalid input", detail="JSON body") from exc
    updates = data.get("updates") if isinstance(data, dict) and "updates" in data else [data]
    if not isinstance(updates, list) or len(updates) > 100:
        raise Problem(422, "validation-error", "Invalid input", detail="1 to 100 updates")
    results = []
    for update in updates:
        if not isinstance(update, dict) or not update.get("stage"):
            results.append({"applied": False, "reason": "stage required"})
            continue
        referral = await find_referral(
            session,
            referral_id=update.get("referral_id"),
            external_ref=update.get("external_ref"),
        )
        if referral is None:
            results.append({"applied": False, "reason": "unknown referral"})
            continue
        if update.get("external_ref") and not (referral.ats or {}).get("external_ref"):
            referral.ats = {
                **(referral.ats or {}),
                "external_ref": str(update["external_ref"])[:120],
            }
        results.append(
            await apply_external(
                session,
                connection,
                referral,
                str(update["stage"]),
                source=f"ats:{connection.id}",
                at_date=update.get("date"),
            )
        )
    connection.last_success_at, connection.health = now(), "healthy"
    return {"results": results}


async def run_status_import(session: AsyncSession, platform: Platform, job: ImportJob) -> ImportJob:
    """CSV of referral_id or external_ref + stage (+ date); a dry run only validates."""
    connection = await session.get(AtsConnection, job.connection_id) if job.connection_id else None
    try:
        parsed = parse_statuses(await platform.file_text(job.file_id) if job.file_id else "")
    except ValueError as exc:  # not text, too many rows, malformed
        job.status, job.finished_at = "failed", now()
        job.errors = [{"row": 0, "field": "file", "message": str(exc)[:200]}]
        return job
    errors = [{"row": e.row, "field": e.field, "message": e.message} for e in parsed.errors]
    ok = 0
    for row in parsed.rows:
        referral = await find_referral(
            session, referral_id=row["referral_id"], external_ref=row["external_ref"]
        )
        if referral is None or referral.status in rules.UNCONFIRMED:
            errors.append(
                {"row": row["row"], "field": "referral_id", "message": "unknown referral"}
            )
            continue
        if job.dry_run:
            target, known = map_stage(connection, row["stage"])
            if review.path_to(rules.Status(referral.status), rules.Status(target)) is None:
                errors.append({"row": row["row"], "field": "stage", "message": "impossible change"})
                continue
            if not known:
                errors.append(
                    {"row": row["row"], "field": "stage", "message": "unknown stage → in_review"}
                )
            ok += 1
            continue
        async with session.begin_nested():
            result = await apply_external(
                session,
                connection,
                referral,
                row["stage"],
                source=f"csv:{job.id}",
                at_date=row["date"],
            )
        if result.get("applied") or result.get("reason") == "unchanged":
            ok += 1
        else:
            errors.append(
                {"row": row["row"], "field": "stage", "message": str(result.get("reason"))}
            )
    job.rows_total, job.rows_ok = parsed.total, ok
    job.rows_failed = len({e["row"] for e in errors if e["row"]})
    job.errors = errors[:500]
    if errors:
        report = Parsed(
            errors=[
                RowError(int(str(e["row"])), str(e["field"]), str(e["message"]))
                for e in errors
                if e["row"]
            ],
            total=parsed.total,
            raw_rows=parsed.raw_rows,
        )
        job.error_file_id = await platform.upload_bytes(
            content=error_file(report, ["referral_id", "external_ref", "stage", "date"]),
            filename=f"{job.id}-errors.csv",
            content_type="text/csv",
            purpose="import_errors",
            org_id=job.tenant_id,
        )
    job.status, job.finished_at = "completed", now()
    return job


# --- periodic CSV files and health ----------------------------------------------------------


CSV_COLUMNS = [
    "referral_id",
    "referred_at",
    "confirmed_at",
    "job_id",
    "job_external_ref",
    "job_title",
    "candidate_name",
    "candidate_mobile",
    "candidate_email",
    "has_resume",
    "referrer_name",
    "referrer_employee_code",
    "relationship",
]


async def csv_file(
    session: AsyncSession,
    platform: Platform,
    connection: AtsConnection,
    *,
    at: datetime | None = None,
) -> ExportJob | None:
    """New referrals for a ``csv`` destination since its last file; withdrawn ones never appear."""
    moment = at or now()
    pending = (
        await session.scalars(
            select(Delivery)
            .where(
                Delivery.connection_id == connection.id,
                Delivery.status == "pending",
                Delivery.kind == "create",
            )
            .order_by(Delivery.created_at)
            .with_for_update(skip_locked=True)
        )
    ).all()
    if not pending:
        return None
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    count = 0
    for delivery in pending:
        referral = await session.get(Referral, delivery.referral_id)
        if referral is None or referral.status == "withdrawn" or referral.anonymized:
            delivery.status = "cancelled"
            continue
        job = await session.get(ReferableJob, referral.job_id)
        member = await session.get(Member, referral.referrer_member_id)
        candidate = unseal(referral.tenant_id, referral.candidate_enc) or {}
        writer.writerow(
            [
                referral.id,
                referral.referred_at.isoformat(),
                referral.confirmed_at.isoformat() if referral.confirmed_at else "",
                referral.job_id,
                job.external_ref if job else "",
                job.title if job else "",
                candidate.get("name") or "",
                candidate.get("mobile") or "",
                candidate.get("email") or "",
                "yes" if referral.resume_file_id else "no",
                member.name if member else "",
                (member.employee_code or "") if member else "",
                (referral.relationship or {}).get("kind") or "",
            ]
        )
        delivery.status, delivery.delivered_at, delivery.attempts = "delivered", moment, 1
        referral.ats = {
            **(referral.ats or {}),
            "connection_id": connection.id,
            "kind": "csv",
            "state": "delivered",
            "synced_at": moment.isoformat(),
        }
        count += 1
    if count == 0:
        return None
    content = b"\xef\xbb\xbf" + buffer.getvalue().encode("utf-8")
    name = f"moaref-referrals-{moment.date().isoformat()}-{connection.id[-6:]}.csv"
    file_id = await platform.upload_bytes(
        content=content,
        filename=name,
        content_type="text/csv",
        purpose="ats_csv",
        org_id=connection.tenant_id,
    )
    export = ExportJob(
        id=new_id("exp"),
        tenant_id=connection.tenant_id,
        kind="ats_csv",
        format="csv",
        filters={
            "connection_id": connection.id,
            "file_name": name,
            "sha256": hashlib.sha256(content).hexdigest(),
        },
        include_contact=True,
        reason="ats_csv_destination",
        file_id=file_id,
        rows=count,
        expires_at=moment + timedelta(days=CSV_FILE_DAYS),
        status="completed",
        requested_by="system",
        created_at=moment,
    )
    session.add(export)
    connection.last_success_at = moment
    return export


async def csv_files_due(
    session: AsyncSession, platform: Platform, *, at: datetime | None = None
) -> int:
    """Daily at 07:00 (or Saturdays for weekly connections), all tenants."""
    moment = at or now()
    is_saturday = moment.astimezone(TEHRAN).weekday() == 5
    made = 0
    for connection in (
        await session.scalars(
            select(AtsConnection).where(
                AtsConnection.kind == "csv", open_tenant(AtsConnection.tenant_id)
            )
        )
    ).all():
        if connection.schedule == "weekly" and not is_saturday:
            continue
        if await csv_file(session, platform, connection, at=moment) is not None:
            made += 1
    return made


async def refresh_health(session: AsyncSession) -> int:
    """Every 15 minutes: health from the last day's deliveries; HR hears when it turns failing."""
    since = now() - timedelta(hours=24)
    rows = (
        await session.execute(
            select(
                Delivery.connection_id,
                func.count().filter(Delivery.status == "delivered"),
                func.count().filter(or_(Delivery.status == "failed", Delivery.attempts > 1)),
            )
            .where(Delivery.created_at >= since)
            .group_by(Delivery.connection_id)
        )
    ).all()
    for connection_id, delivered, troubled in rows:
        connection = await session.get(AtsConnection, connection_id)
        if connection is None or connection.kind in {"csv", "none"}:
            continue
        total = delivered + troubled
        rate = troubled / total if total else 0.0
        health = "healthy" if rate < 0.1 else "degraded" if rate < 0.5 else "failing"
        if health == "failing" and connection.health != "failing":
            queue(
                session,
                tenant_id=connection.tenant_id,
                template="moaref.connection_failing",
                recipient="role",
                ref="admin",
                channels=["in_app", "email"],
                data={"connection_id": connection.id},
                key=f"failing:{connection.id}:{now().date()}",
            )
        connection.health = health
    return len(rows)
