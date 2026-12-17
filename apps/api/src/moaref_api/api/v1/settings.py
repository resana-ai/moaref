"""Organisation settings, customer webhooks and the activity view (product doc §6 "settings,
customer webhooks and activity")."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Query, Response, status
from sqlalchemy import select

from moaref_api.access import Actor, requires
from moaref_api.api.v1.limits import HR_WRITE
from moaref_api.concurrency import check_if_match, set_etag
from moaref_api.deps import PlatformDep, TenantDB
from moaref_api.errors import Problem, problem_responses
from moaref_api.events.outbox import audit
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.ops import Activity, AtsConnection
from moaref_api.models.program import OrgSettings
from moaref_api.models.reward import PayrollMapping
from moaref_api.pagination import Cursor, Limit, Page, paginate
from moaref_api.schemas.reports import (
    ActivityOut,
    SettingsOut,
    SettingsPatch,
    WebhookDeliveryOut,
    WebhookIn,
    WebhookOut,
    WebhookPatch,
)
from moaref_api.services import sync
from moaref_api.services.common import changes, get_or_404, org_settings

router = APIRouter(tags=["settings"], route_class=IdempotentRoute)

VIEW = requires("moaref.settings:read", "org:admin", "org:hr")
WRITE = requires("moaref.settings:write", "org:admin", "org:hr")
ADMIN_VIEW = requires("moaref.settings:read", "org:admin")
ADMIN = requires("moaref.settings:write", "org:admin")
IfMatch = Annotated[str | None, Header(description='ETag of the copy you edited, e.g. "3"')]
BRANDING_KEYS = {"name", "logo_url", "accent", "welcome"}


def settings_out(row: OrgSettings) -> SettingsOut:
    return SettingsOut(
        daily_direct_limit=row.daily_direct_limit,
        default_ats_connection_id=row.default_ats_connection_id,
        payroll_cutoff_day=row.payroll_cutoff_day,
        payroll_mapping_id=row.payroll_mapping_id,
        stale_referral_days=row.stale_referral_days,
        retention_months=row.retention_months,
        branding=row.branding or {},
        hr_digest=row.hr_digest,
        version=row.version,
    )


@router.get("/settings", summary="Organisation settings")
async def get_settings_(
    session: TenantDB, actor: Annotated[Actor, Depends(VIEW)], response: Response
) -> SettingsOut:
    row = await org_settings(session, actor.org_id)
    set_etag(response, row.version)
    return settings_out(row)


@router.patch(
    "/settings",
    summary="Change settings (If-Match)",
    responses=problem_responses(412, 428),
    dependencies=[HR_WRITE],
)
async def patch_settings(
    patch: SettingsPatch,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(WRITE)],
    response: Response,
    if_match: IfMatch = None,
) -> SettingsOut:
    row = await org_settings(session, actor.org_id)
    check_if_match(if_match, row.version)
    values = changes(patch, frozenset({"default_ats_connection_id", "payroll_mapping_id"}))
    if values.get("default_ats_connection_id"):
        await get_or_404(session, AtsConnection, values["default_ats_connection_id"])
    if values.get("payroll_mapping_id"):
        await get_or_404(session, PayrollMapping, values["payroll_mapping_id"])
    if (
        "retention_months" in values
        and values["retention_months"] != 12
        and (await platform.entitlements(actor.org_id)).plan == "free"
    ):
        raise Problem(403, "plan-limit-reached", "Plan limit reached", limit="retention")
    if "branding" in values and values["branding"] is not None:
        unknown = set(values["branding"]) - BRANDING_KEYS
        if unknown:
            raise Problem(
                422, "validation-error", "Invalid input", detail=f"branding keys: {sorted(unknown)}"
            )
    for key, value in values.items():
        setattr(row, key, value)
    row.version += 1
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="settings.update",
        target=actor.org_id,
        details={"fields": sorted(values)},
    )
    set_etag(response, row.version)
    return settings_out(row)


# --- customer webhooks (Core integrations) ---------------------------------------------------


def _delivery(data: dict[str, Any]) -> WebhookDeliveryOut:
    outcome = data.get("outcome") or data.get("status")
    return WebhookDeliveryOut(
        id=str(data["id"]),
        event=data.get("event") or data.get("event_type"),
        status=outcome if outcome in ("delivered", "failed") else "retrying",
        http_status=data.get("http_status"),
        attempts=int(data.get("attempts") or 0),
        error=data.get("error"),
        at=data.get("at"),
        next_attempt_at=data.get("next_attempt_at"),
    )


def _webhook(data: dict[str, Any], secret: str | None = None) -> WebhookOut:
    return WebhookOut(
        id=str(data["id"]),
        url=str(data["url"]),
        events=list(data.get("events") or []),
        description=data.get("description"),
        active=bool(data.get("active", True)),
        created_at=data.get("created_at"),
        secret=secret,
    )


@router.get("/webhooks", tags=["webhooks"], summary="Subscriptions to Moaref's public events")
async def list_webhooks(
    platform: PlatformDep, actor: Annotated[Actor, Depends(ADMIN_VIEW)]
) -> list[WebhookOut]:
    return [_webhook(h) for h in await platform.webhook_subscriptions(actor.org_id)]


@router.post(
    "/webhooks",
    status_code=status.HTTP_201_CREATED,
    tags=["webhooks"],
    summary="Subscribe (secret shown once)",
)
async def create_webhook(
    data: WebhookIn,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(ADMIN)],
) -> WebhookOut:
    sync.validate_endpoint(data.url)
    allowed = (await platform.entitlements(actor.org_id)).limit("webhooks")  # -1: unlimited
    current = await platform.webhook_subscriptions(actor.org_id)
    if 0 <= allowed <= len(current):
        raise Problem(
            403, "plan-limit-reached", "Plan limit reached", limit="webhooks", allowed=allowed
        )
    created = await platform.create_webhook_subscription(
        org_id=actor.org_id, url=data.url, events=list(data.events), description=data.description
    )
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="webhook.create",
        target=str(created["id"]),
    )
    return _webhook(created, secret=created.get("secret"))


async def _find(platform: PlatformDep, org_id: str, webhook_id: str) -> dict[str, Any]:
    for hook in await platform.webhook_subscriptions(org_id):
        if hook["id"] == webhook_id:
            return hook
    raise Problem(404, "not-found", "Not found")


@router.get("/webhooks/{webhook_id}", tags=["webhooks"], summary="A subscription")
async def get_webhook(
    webhook_id: str, platform: PlatformDep, actor: Annotated[Actor, Depends(ADMIN_VIEW)]
) -> WebhookOut:
    return _webhook(await _find(platform, actor.org_id, webhook_id))


@router.patch("/webhooks/{webhook_id}", tags=["webhooks"], summary="Change events, URL or pause")
async def patch_webhook(
    webhook_id: str,
    data: WebhookPatch,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(ADMIN)],
) -> WebhookOut:
    await _find(platform, actor.org_id, webhook_id)
    if data.url is not None:
        sync.validate_endpoint(data.url)
    updated = await platform.update_webhook_subscription(
        org_id=actor.org_id,
        subscription_id=webhook_id,
        changes=changes(data, frozenset({"description"})),
    )
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="webhook.update",
        target=webhook_id,
    )
    return _webhook(updated)


@router.delete(
    "/webhooks/{webhook_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["webhooks"],
    summary="Unsubscribe",
)
async def delete_webhook(
    webhook_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(ADMIN)],
) -> None:
    await _find(platform, actor.org_id, webhook_id)
    await platform.delete_webhook_subscription(org_id=actor.org_id, subscription_id=webhook_id)
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="webhook.delete",
        target=webhook_id,
    )


@router.post("/webhooks/{webhook_id}/test", tags=["webhooks"], summary="Send a test event")
async def test_webhook(
    webhook_id: str, platform: PlatformDep, actor: Annotated[Actor, Depends(ADMIN)]
) -> WebhookDeliveryOut:
    await _find(platform, actor.org_id, webhook_id)
    return _delivery(
        await platform.test_webhook_subscription(org_id=actor.org_id, subscription_id=webhook_id)
    )


@router.post(
    "/webhooks/{webhook_id}/rotate-secret",
    tags=["webhooks"],
    summary="New signing secret (shown once)",
)
async def rotate_webhook_secret(
    webhook_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(ADMIN)],
) -> WebhookOut:
    hook = await _find(platform, actor.org_id, webhook_id)
    secret = await platform.rotate_webhook_secret(org_id=actor.org_id, subscription_id=webhook_id)
    audit(
        session,
        tenant_id=actor.org_id,
        actor=actor.user_id,
        action="webhook.rotate_secret",
        target=webhook_id,
    )
    return _webhook(hook, secret=secret)


@router.get(
    "/webhooks/{webhook_id}/deliveries", tags=["webhooks"], summary="Deliveries and retries"
)
async def webhook_deliveries(
    webhook_id: str, platform: PlatformDep, actor: Annotated[Actor, Depends(ADMIN_VIEW)]
) -> list[WebhookDeliveryOut]:
    await _find(platform, actor.org_id, webhook_id)
    return [
        _delivery(d)
        for d in await platform.webhook_deliveries(org_id=actor.org_id, subscription_id=webhook_id)
    ]


# --- activity ----------------------------------------------------------------------------


@router.get("/activity", tags=["activity"], summary="Decisions, exports and settings changes")
async def activity(
    session: TenantDB,
    actor: Annotated[Actor, Depends(ADMIN_VIEW)],
    limit: Limit = 20,
    cursor: Cursor = None,
    action: Annotated[
        str | None, Query(max_length=60, description="Prefix, e.g. `reward.`")
    ] = None,
    actor_id: Annotated[str | None, Query(alias="actor")] = None,
    target: str | None = None,
) -> Page[ActivityOut]:
    stmt = select(Activity)
    if action:
        stmt = stmt.where(Activity.action.startswith(action))
    if actor_id:
        stmt = stmt.where(Activity.actor == actor_id)
    if target:
        stmt = stmt.where(Activity.target == target)
    rows, next_cursor = await paginate(
        session, stmt, created_at=Activity.at, id_=Activity.id, limit=limit, cursor=cursor
    )
    return Page(
        items=[
            ActivityOut(
                id=a.id,
                actor=a.actor,
                agent=a.agent,
                action=a.action,
                target=a.target,
                details=a.details,
                at=a.at,
            )
            for a in rows
        ],
        next_cursor=next_cursor,
    )
