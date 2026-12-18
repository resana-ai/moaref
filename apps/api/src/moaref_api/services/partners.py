"""Calls to the other products of the Resana hire stack, with the tokens Core issues for them.

Each call is optional: without the product's URL, or when it does not answer, Moaref goes on with
what the product's event said.
"""

from datetime import date
from typing import Any

import httpx
import structlog

from moaref_api.errors import Problem
from moaref_api.platform import Platform
from moaref_api.services import sync
from moaref_api.settings import get_settings

log = structlog.get_logger()

FORI_HIRES_SCOPE = "fori.hires:read"


async def fori_start_date(
    platform: Platform, *, tenant_id: str, application_id: str, since: date
) -> date | None:
    """The first working day of a Fori hire, from Fori's ``GET /v1/hires`` (start date, branch
    and role only: no name, phone or pay). Fori lists only hires whose applicant granted the
    hand-over; None when Fori is not configured, does not answer, or does not list it."""
    base = get_settings().fori_api_url
    if base is None:
        return None
    try:
        token = await platform.product_token("fori", FORI_HIRES_SCOPE)
        response = await sync.http_client().get(
            f"{str(base).rstrip('/')}/v1/hires",
            params={"from": since.isoformat()},
            headers={"Authorization": f"Bearer {token}", "X-Resana-Org": tenant_id},
        )
        response.raise_for_status()
        hires: Any = response.json()
    except (httpx.HTTPError, ValueError, Problem) as exc:
        log.warning("fori_hires_unavailable", tenant_id=tenant_id, error=type(exc).__name__)
        return None
    for hire in hires if isinstance(hires, list) else []:
        if isinstance(hire, dict) and hire.get("application_id") == application_id:
            try:
                return date.fromisoformat(str(hire.get("start_date"))[:10])
            except ValueError:
                return None
    return None
