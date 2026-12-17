"""Record Postgres job creation and its retry guard in the same tenant transaction."""

import hashlib
import json
from datetime import timedelta

from fastapi import Request, Response
from sqlalchemy import BigInteger, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.access import Actor
from moaref_api.concurrency import set_etag
from moaref_api.errors import Problem
from moaref_api.idempotency import TTL_SECONDS, previous_token_receipt
from moaref_api.models.ops import JobCreationReceipt
from moaref_api.models.program import ReferableJob
from moaref_api.platform import Platform
from moaref_api.schemas.jobs import JobIn, JobOut
from moaref_api.services import jobs
from moaref_api.services.common import now


def _hash(*values: object) -> str:
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def receipt_id(actor: Actor, key: str) -> str:
    p = actor.principal
    return _hash("POST /v1/jobs", actor.org_id, actor.user_id, p.agent, p.run_id, key)


async def _claim(session: AsyncSession, identity: str) -> JobCreationReceipt | None:
    advisory = int.from_bytes(bytes.fromhex(identity[:16]), signed=True)
    locked = await session.scalar(
        select(func.pg_try_advisory_xact_lock(literal(advisory, type_=BigInteger)))
    )
    if not locked:
        raise Problem(409, "idempotency-in-progress", "Request still in progress", retry_after=2)
    receipt = await session.get(JobCreationReceipt, identity, with_for_update=True)
    if receipt and receipt.expires_at <= now():
        await session.delete(receipt)
        await session.flush()
        return None
    return receipt


async def _replay(
    session: AsyncSession,
    actor: Actor,
    receipt: JobCreationReceipt,
    permissions: str,
    fingerprint: str,
) -> JobOut:
    if receipt.tenant_id != actor.org_id or receipt.permission_hash != permissions:
        raise Problem(403, "job-receipt-access-changed", "Access changed")
    if receipt.request_hash != fingerprint:
        raise Problem(422, "idempotency-key-reused", "Idempotency-Key reused")
    job = await session.get(ReferableJob, receipt.job_id, with_for_update=True)
    if job is None or job.tenant_id != actor.org_id or job.version != receipt.job_version:
        raise Problem(409, "job-receipt-updated", "Job changed")
    result = await jobs.job_out(session, job)
    if _hash(result.model_dump(mode="json")) != receipt.result_hash:
        raise Problem(409, "job-receipt-updated", "Job changed")
    return result


async def create_once(
    request: Request,
    response: Response,
    session: AsyncSession,
    platform: Platform,
    actor: Actor,
    data: JobIn,
) -> JobOut:
    key = request.headers.get("idempotency-key")
    if not key:
        job = await jobs.create_job(session, platform, actor, data)
        set_etag(response, job.version)
        return await jobs.job_out(session, job)

    identity = receipt_id(actor, key)
    permissions = _hash(
        sorted(actor.roles), sorted(actor.principal.scopes), actor.principal.via_core
    )
    fingerprint = hashlib.sha256(
        request.scope.get("query_string", b"") + b"\0" + await request.body()
    ).hexdigest()
    receipt = await _claim(session, identity)
    if receipt is not None:
        result = await _replay(session, actor, receipt, permissions, fingerprint)
        response.headers["Idempotent-Replayed"] = "true"
    else:
        # Old Redis keys cannot attest to the roles active on the first submission.
        if await previous_token_receipt(request, key):
            raise Problem(409, "job-receipt-review", "Review prior submission")
        created = await jobs.create_job(session, platform, actor, data)
        result = await jobs.job_out(session, created)
        session.add(
            JobCreationReceipt(
                tenant_id=actor.org_id,
                id=identity,
                request_hash=fingerprint,
                permission_hash=permissions,
                result_hash=_hash(result.model_dump(mode="json")),
                job_id=created.id,
                job_version=created.version,
                expires_at=now() + timedelta(seconds=TTL_SECONDS),
            )
        )
        await session.flush()
    set_etag(response, result.version)
    return result
