"""Sync destinations, deliveries and the inbound status webhook (product doc §6 "sync
destinations")."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from moaref_api.access import Actor, requires
from moaref_api.api.v1.limits import HR_WRITE, per_ip
from moaref_api.concurrency import check_if_match, set_etag
from moaref_api.db import SessionMaker, system_session, tenant_session
from moaref_api.deps import PlatformDep, TenantDB, get_sessionmaker
from moaref_api.errors import Problem, problem_responses
from moaref_api.events.outbox import emit
from moaref_api.idempotency import IdempotentRoute
from moaref_api.ids import new_id
from moaref_api.models.ops import AtsConnection, Delivery, ExportJob, ImportJob
from moaref_api.pagination import Cursor, Limit, Page, paginate
from moaref_api.ratelimit import counters, limit
from moaref_api.schemas.common import LinkHost
from moaref_api.schemas.jobs import ImportJobOut
from moaref_api.services import sync as service
from moaref_api.services.common import get_or_404, now
from moaref_api.services.exports import INTERNAL_JOBS

router = APIRouter(tags=["ats"], route_class=IdempotentRoute)

VIEW = requires("moaref.ats:read", "org:admin", "org:hr")
WRITE = requires("moaref.ats:write", "org:admin", "org:hr")
ADMIN = requires("moaref.ats:write", "org:admin")
IfMatch = Annotated[str | None, Header(description='ETag of the copy you edited, e.g. "3"')]


class ConnectionIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kind: Literal["kadr", "core", "webhook", "email", "csv", "none"]
    endpoint: Annotated[str, Field(max_length=500), LinkHost] | None = None
    email_to: str | None = Field(None, max_length=200)
    status_mapping: dict[str, str] = Field(default_factory=dict)
    schedule: Literal["daily", "weekly"] | None = None
    make_default: bool = False


class ConnectionPatch(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    endpoint: Annotated[str, Field(max_length=500), LinkHost] | None = None
    email_to: str | None = Field(None, max_length=200)
    status_mapping: dict[str, str] | None = None
    schedule: Literal["daily", "weekly"] | None = None


class ConnectionOut(BaseModel):
    id: str
    name: str
    kind: str
    endpoint: str | None
    email_to: str | None
    status_mapping: dict[str, str]
    schedule: str | None
    health: str
    last_error: str | None
    last_success_at: Any
    has_secret: bool
    inbound_url: str
    pending_deliveries: int
    version: int
    created_at: Any
    secret: str | None = Field(
        None, description="Signing secret, shown once (creation and rotation)"
    )


class StatusImportIn(BaseModel):
    file_id: str
    dry_run: bool = True


class SecretOut(BaseModel):
    secret: str


async def _out(
    session: TenantDB, connection: AtsConnection, secret: str | None = None
) -> ConnectionOut:
    data = service.connection_out(
        connection, pending=await service.pending_count(session, connection.id)
    )
    return ConnectionOut(**data, secret=secret)


@router.get("/ats-connections", summary="Destinations and their health")
async def list_connections(
    session: TenantDB, actor: Annotated[Actor, Depends(VIEW)]
) -> list[ConnectionOut]:
    rows = (await session.scalars(select(AtsConnection).order_by(AtsConnection.created_at))).all()
    return [await _out(session, c) for c in rows]


@router.post(
    "/ats-connections",
    status_code=status.HTTP_201_CREATED,
    summary="Add a destination (webhook signing secret shown once)",
    dependencies=[HR_WRITE],
)
async def create_connection(
    data: ConnectionIn,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(WRITE)],
) -> ConnectionOut:
    entitlements = await platform.entitlements(actor.org_id)
    if data.kind in {"webhook", "kadr", "core", "csv"} and entitlements.plan == "free":
        raise Problem(403, "plan-limit-reached", "Plan limit reached", limit="destinations")
    connection, secret = await service.create_connection(session, actor, data.model_dump())
    await session.flush()
    return await _out(session, connection, secret if connection.kind == "webhook" else None)


@router.get("/ats-connections/{connection_id}", summary="A destination")
async def get_connection(
    connection_id: str,
    session: TenantDB,
    actor: Annotated[Actor, Depends(VIEW)],
    response: Response,
) -> ConnectionOut:
    connection = await get_or_404(session, AtsConnection, connection_id)
    set_etag(response, connection.version)
    return await _out(session, connection)


@router.patch(
    "/ats-connections/{connection_id}",
    summary="Edit a destination or its status mapping (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def patch_connection(
    connection_id: str,
    patch: ConnectionPatch,
    session: TenantDB,
    actor: Annotated[Actor, Depends(WRITE)],
    response: Response,
    if_match: IfMatch = None,
) -> ConnectionOut:
    connection = await get_or_404(session, AtsConnection, connection_id, lock=True)
    check_if_match(if_match, connection.version)
    service.patch_connection(connection, patch.model_dump(exclude_unset=True))
    set_etag(response, connection.version)
    return await _out(session, connection)


@router.delete(
    "/ats-connections/{connection_id}",
    summary="Delete; pending deliveries are cancelled or moved",
    dependencies=[HR_WRITE],
)
async def delete_connection(
    connection_id: str,
    session: TenantDB,
    actor: Annotated[Actor, Depends(WRITE)],
    pending: Annotated[Literal["cancel", "move"], Query()] = "cancel",
    move_to: str | None = None,
) -> dict[str, int]:
    connection = await get_or_404(session, AtsConnection, connection_id, lock=True)
    count = await service.delete_connection(
        session, actor, connection, pending=pending, move_to=move_to
    )
    return {"pending_handled": count}


@router.post("/ats-connections/{connection_id}/test", summary="Send a sample with made-up data")
async def test_connection(
    connection_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(WRITE)],
) -> dict[str, Any]:
    connection = await get_or_404(session, AtsConnection, connection_id)
    return await service.test_connection(platform, service.http_client(), connection)


@router.post(
    "/ats-connections/{connection_id}/rotate-secret", summary="New signing secret (shown once)"
)
async def rotate_secret(
    connection_id: str, session: TenantDB, actor: Annotated[Actor, Depends(ADMIN)]
) -> SecretOut:
    connection = await get_or_404(session, AtsConnection, connection_id, lock=True)
    return SecretOut(secret=await service.rotate_secret(session, actor, connection))


@router.get(
    "/ats-connections/{connection_id}/deliveries", summary="Delivery log without personal data"
)
async def list_deliveries(
    connection_id: str,
    session: TenantDB,
    actor: Annotated[Actor, Depends(VIEW)],
    limit: Limit = 20,
    cursor: Cursor = None,
    status_filter: Annotated[
        str | None, Query(alias="status", pattern="^(pending|delivered|failed|cancelled)$")
    ] = None,
) -> Page[dict[str, Any]]:
    await get_or_404(session, AtsConnection, connection_id)
    stmt = select(Delivery).where(Delivery.connection_id == connection_id)
    if status_filter:
        stmt = stmt.where(Delivery.status == status_filter)
    rows, next_cursor = await paginate(
        session, stmt, created_at=Delivery.created_at, id_=Delivery.id, limit=limit, cursor=cursor
    )
    return Page(items=[service.delivery_out(d) for d in rows], next_cursor=next_cursor)


@router.post(
    "/ats-connections/{connection_id}/deliveries/{delivery_id}/retry",
    summary="Send one delivery again",
    dependencies=[HR_WRITE],
)
async def retry_delivery(
    connection_id: str, delivery_id: str, session: TenantDB, actor: Annotated[Actor, Depends(WRITE)]
) -> dict[str, Any]:
    delivery = await get_or_404(session, Delivery, delivery_id, lock=True)
    if delivery.connection_id != connection_id:
        raise Problem(404, "not-found", "Not found")
    return service.delivery_out(await service.retry(session, actor, delivery))


@router.get(
    "/ats-connections/{connection_id}/files", summary="Periodic CSV files (15-minute links)"
)
async def list_files(
    connection_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(VIEW)],
) -> list[dict[str, Any]]:
    await get_or_404(session, AtsConnection, connection_id)
    rows = (
        await session.scalars(
            select(ExportJob)
            .where(
                ExportJob.kind == "ats_csv",
                ExportJob.filters["connection_id"].astext == connection_id,
            )
            .order_by(ExportJob.created_at.desc())
            .limit(60)
        )
    ).all()
    out = []
    for row in rows:
        live = row.file_id is not None and (row.expires_at is None or row.expires_at > now())
        out.append(
            {
                "id": row.id,
                "file_name": row.filters.get("file_name"),
                "sha256": row.filters.get("sha256"),
                "rows": row.rows,
                "created_at": row.created_at,
                "expires_at": row.expires_at,
                "url": await platform.file_url(str(row.file_id), ttl_seconds=900) if live else None,
            }
        )
    return out


@router.post(
    "/ats-connections/{connection_id}/status-import",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Import statuses from CSV (referral_id or external_ref, stage, date)",
    dependencies=[HR_WRITE],
)
async def status_import(
    connection_id: str,
    data: StatusImportIn,
    session: TenantDB,
    actor: Annotated[Actor, Depends(WRITE)],
) -> ImportJobOut:
    await get_or_404(session, AtsConnection, connection_id)
    job = ImportJob(
        id=new_id("imp"),
        tenant_id=actor.org_id,
        kind="ats_status",
        connection_id=connection_id,
        file_id=data.file_id,
        dry_run=data.dry_run,
        created_by=actor.user_id,
        created_at=now(),
        errors=[],
    )
    session.add(job)
    emit(
        session,
        type=INTERNAL_JOBS,
        subject=job.id,
        data={"kind": "ats_status", "id": job.id},
        tenant_id=actor.org_id,
    )
    await session.flush()
    return ImportJobOut.model_validate(job)


@router.get(
    "/ats-connections/{connection_id}/status-import/{import_id}",
    summary="Result of a status import",
)
async def get_status_import(
    connection_id: str, import_id: str, session: TenantDB, actor: Annotated[Actor, Depends(VIEW)]
) -> ImportJobOut:
    job = await get_or_404(session, ImportJob, import_id)
    if job.kind != "ats_status" or job.connection_id != connection_id:
        raise Problem(404, "not-found", "Not found")
    return ImportJobOut.model_validate(job)


@router.post(
    "/sync/{connection_id}/status",
    summary="Inbound status from an ATS, signed with Resana-Signature (HMAC-SHA256, 5 minutes)",
    responses=problem_responses(401),
    dependencies=[Depends(per_ip("sync-inbound", 600))],
    openapi_extra={"security": []},
)
async def inbound_status(
    connection_id: str,
    request: Request,
    sessionmaker: Annotated[SessionMaker, Depends(get_sessionmaker)],
    resana_signature: Annotated[str | None, Header()] = None,
    x_moaref_signature: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    body = await request.body()
    await limit(counters(request), f"sync:{connection_id}", allowed=600, window_seconds=60)
    async with system_session(sessionmaker) as lookup:
        tenant_id = await lookup.scalar(
            select(AtsConnection.tenant_id).where(AtsConnection.id == connection_id)
        )
    if tenant_id is None:
        raise Problem(401, "ats-signature-invalid", "Invalid or expired signature")
    async with tenant_session(sessionmaker, tenant_id) as session:
        connection = await get_or_404(session, AtsConnection, connection_id)
        return await service.inbound_status(
            session, connection, body, resana_signature or x_moaref_signature
        )
