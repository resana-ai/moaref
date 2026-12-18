"""Helpers shared by the services: lookups, encryption, settings, plan limits and time."""

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any, TypeVar
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.errors import Problem
from moaref_api.models.program import OrgSettings
from moaref_api.platform import Platform
from moaref_api.settings import get_settings
from moaref_common.crypto import FieldCipher
from moaref_common.money import Money

TEHRAN = ZoneInfo("Asia/Tehran")
T = TypeVar("T")


def now() -> datetime:
    return datetime.now(UTC)


def today_tehran(at: datetime | None = None) -> date:
    return (at or now()).astimezone(TEHRAN).date()


def next_midnight_tehran(at: datetime | None = None) -> datetime:
    local = (at or now()).astimezone(TEHRAN)
    midnight = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), TEHRAN)
    return midnight.astimezone(UTC)


def start_of_day_tehran(at: datetime | None = None) -> datetime:
    local = (at or now()).astimezone(TEHRAN)
    return datetime.combine(local.date(), datetime.min.time(), TEHRAN).astimezone(UTC)


def money(amount_irr: int | None) -> Money | None:
    return Money(amount=amount_irr) if amount_irr is not None else None


def secret() -> bytes:
    return get_settings().secret_bytes


def cipher() -> FieldCipher:
    return FieldCipher(secret())


def seal(tenant_id: str, value: dict[str, Any] | str) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return cipher().encrypt(tenant_id, text)


def unseal(tenant_id: str, token: str | None) -> Any:
    if token is None:
        return None
    text = cipher().decrypt(tenant_id, token)
    try:
        return json.loads(text)
    except ValueError:
        return text


def unseal_text(tenant_id: str, token: str | None) -> str | None:
    return cipher().decrypt(tenant_id, token) if token else None


async def get_or_404[M](
    session: AsyncSession, model: type[M], row_id: str, *, lock: bool = False
) -> M:
    """The row by primary key (any key name), or 404; ``lock`` takes ``SELECT … FOR UPDATE``."""
    row = await session.get(model, row_id, with_for_update=lock or None, populate_existing=lock)
    if row is None:
        raise Problem(404, "not-found", "Not found")
    return row


async def org_settings(session: AsyncSession, tenant_id: str) -> OrgSettings:
    row = await session.get(OrgSettings, tenant_id)
    if row is None:
        row = OrgSettings(tenant_id=tenant_id, branding={})
        session.add(row)
        await session.flush()
    return row


async def enforce_limit(
    session: AsyncSession,
    platform: Platform,
    org_id: str,
    *,
    limit_key: str,
    count_stmt: Any,
    adding: int = 1,
) -> None:
    """Plan quotas from Core entitlements: ``-1`` is unlimited, a missing key falls back to the
    free plan's value (product doc §3 "quotas and limits")."""
    entitlements = await platform.entitlements(org_id)
    free = {"members": 25, "programs": 1, "open_jobs": 5, "webhooks": 0, "exports_per_day": 5}
    limit = entitlements.limits.get(limit_key, free.get(limit_key, -1))
    if limit < 0:
        return
    # counted and taken in one step: two requests at once cannot both take the last place
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:what, 0))"),
        {"what": f"moaref-{limit_key}:{org_id}"},
    )
    current = int(await session.scalar(count_stmt) or 0)
    if current + adding > limit:
        raise Problem(
            403, "plan-limit-reached", "Plan limit reached", limit=limit_key, allowed=limit
        )


def count_of(model: Any, *where: Any) -> Any:
    return select(func.count()).select_from(model).where(*where)


def changes(patch: BaseModel, clearable: frozenset[str] = frozenset()) -> dict[str, Any]:
    """What a partial update sets. ``null`` clears the ``clearable`` fields; on any other field it
    leaves the value as it is, like a field left out, since the column behind it is never empty."""
    return {
        key: value
        for key, value in patch.model_dump(exclude_unset=True).items()
        if value is not None or key in clearable
    }


def require_reason(reason: str | None, *, min_length: int = 3) -> str:
    text = (reason or "").strip()
    if len(text) < min_length:
        raise Problem(422, "reason-required", "A reason is required", min_length=min_length)
    return text
