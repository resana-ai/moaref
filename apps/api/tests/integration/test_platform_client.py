"""The API's client of Core when Core says no or cannot be reached: problems a person can act
on, never a stack trace."""

import socket
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from moaref_api.errors import Problem
from moaref_api.platform.http import HttpPlatform
from moaref_api.settings import get_settings

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _closed_port() -> int:
    with socket.socket() as probe:  # bound, then released: nothing listens there
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


async def test_an_unreachable_core_is_a_503(app: FastAPI) -> None:
    url = f"http://127.0.0.1:{_closed_port()}"
    settings = get_settings().model_copy(
        update={"platform_api_url": f"{url}/platform/v1", "platform_token_url": f"{url}/token"}
    )
    unreachable = HttpPlatform(settings)
    for call in (unreachable.entitlements("org_x"), unreachable.delete_file("fil_x")):
        with pytest.raises(Problem) as down:
            await call
        assert (down.value.status, down.value.slug) == (503, "upstream-unavailable")
    without_token_url = HttpPlatform(settings.model_copy(update={"platform_token_url": None}))
    with pytest.raises(Problem) as unconfigured:
        await without_token_url.entitlements("org_x")
    assert unconfigured.value.status == 503


async def test_an_organisation_without_moaref_gets_a_403(
    app: FastAPI, client: AsyncClient, as_user: Any, people: Any
) -> None:
    """Moaref answers for an organisation only while it has Moaref installed at Core."""
    org, owner = people.org("org_other"), people.person("usr_other")
    people.core.uninstall(org, owner)
    try:
        with pytest.raises(Problem) as refused:
            await app.state.platform.entitlements(org)
        assert (refused.value.status, refused.value.slug) == (403, "org-not-installed")
        as_user("usr_other", org="org_other")
        answer = await client.get("/v1/programs")
        assert answer.status_code == 403, answer.text
        assert answer.json()["code"] == "org_not_installed"
    finally:
        assert "moaref" in people.core.install(org, owner)
    assert (await app.state.platform.entitlements(org)).plan
