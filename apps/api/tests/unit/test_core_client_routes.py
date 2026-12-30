"""Public Core client methods validate dynamic route identifiers before issuing credentials."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest

from moaref_api.errors import Problem
from moaref_api.platform.http import HttpPlatform
from moaref_api.settings import Settings

pytestmark = pytest.mark.anyio
ORG = "org_demo"
BASE = "https://core.invalid/platform/v1"


@asynccontextmanager
async def capture(*, webhook_status: int = 200) -> AsyncIterator[tuple[HttpPlatform, list[bytes]]]:
    paths: list[bytes] = []

    def respond(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.raw_path.split(b"?")[0])
        if request.url.path == "/token":
            return httpx.Response(200, json={"access_token": "test", "expires_in": 300})
        if "/webhook-subscriptions" in request.url.path and webhook_status != 200:
            return httpx.Response(
                webhook_status,
                json={"code": "validation_error", "detail": "rejected endpoint details"},
            )
        if request.url.raw_path.endswith(b"/gone"):
            return httpx.Response(404, json={"code": "not_found"})
        return httpx.Response(200, json={"url": "https://files.invalid/a", "version": 1})

    async with httpx.AsyncClient(
        base_url=BASE, transport=httpx.MockTransport(respond)
    ) as transport:
        client = HttpPlatform(
            Settings(
                database_url="postgresql+asyncpg://test:test@localhost/test",
                oidc_issuer="https://core.invalid",
                oidc_jwks_url="https://core.invalid/jwks",
                secret_key="s" * 40,
                platform_api_url=BASE,
                platform_token_url="https://core.invalid/token",
            )
        )
        await client.aclose()
        client._http = transport
        yield client, paths


@pytest.mark.parametrize(
    "bad",
    [
        "",
        ".",
        "..",
        "item/other",
        "item?next",
        "a@b",
        "item#fragment",
        "item\\file",
        "%2F",
        "x y",
        "abc\n",
        "a\0b",
        "a" * 256,
    ],
)
async def test_client_refuses_invalid_route_fields_before_any_request(bad: str) -> None:
    async with capture() as (client, paths):
        v = bad
        for invoke in (
            lambda: client.get_user(v),
            lambda: client.get_org(v),
            lambda: client.org_members(v),
            lambda: client.verify_otp(otp_id=v, code="000000"),
            lambda: client.disconnect_bot(user_token="test", org_id=ORG, connection_id=v),
            lambda: client.hook_ping(user_token="test", org_id=ORG, ping_id=v),
            lambda: client.bot_reply(
                org_id=ORG, connection_id=v, update_id=4, text="test", buttons=None, key="test"
            ),
            lambda: client.answer_callback(org_id=ORG, connection_id=v, callback_query_id="ref"),
            lambda: client.register_prompt("prompts/moaref/" + v, {}),
            lambda: client.file_text(v),
            lambda: client.file_url(v),
            lambda: client.delete_file(v),
            lambda: client.revoke_grant(v),
            lambda: client.get_job(v),
            lambda: client.report_dsr_result(dsr_id=v, status="done"),
            lambda: client.get_approval(v, ORG),
            lambda: client.approval_outcome(approval_id=v, org_id=ORG, status="done", result={}),
            lambda: client.update_webhook_subscription(org_id=ORG, subscription_id=v, changes={}),
            lambda: client.delete_webhook_subscription(org_id=ORG, subscription_id=v),
            lambda: client.test_webhook_subscription(org_id=ORG, subscription_id=v),
            lambda: client.rotate_webhook_secret(org_id=ORG, subscription_id=v),
            lambda: client.webhook_deliveries(org_id=ORG, subscription_id=v),
            lambda: client.integration_call(org_id=ORG, provider=v, action="status", arguments={}),
            lambda: client.integration_call(org_id=ORG, provider="bale", action=v, arguments={}),
        ):
            with pytest.raises(Problem) as rejected:
                await invoke()
            assert rejected.value.status == 404
            assert not paths


async def test_valid_id_keeps_one_encoded_segment() -> None:
    async with capture() as (client, paths):
        assert await client.file_url("file:rec.1") == "https://files.invalid/a"
        assert paths == [b"/token", b"/platform/v1/files/file%3Arec.1/url"]


async def test_prompt_namespace_and_upstream_missing_records() -> None:
    async with capture() as (client, paths):
        for wrong in (
            "outside",
            "prompts/other/share_message",
            "prompts/moaref/extra/name",
            "PROMPTS/moaref/share_message",
        ):
            with pytest.raises(Problem):
                await client.register_prompt(wrong, {})
        assert not paths
        assert await client.register_prompt("prompts/moaref/share_message", {}) == {
            "url": "https://files.invalid/a",
            "version": 1,
        }
        assert paths[-1] == b"/platform/v1/ai/prompts/prompts/moaref/share_message"
        assert await client.get_job("gone") is None
        assert await client.get_approval("gone", ORG) is None
        await client.delete_file("gone")
        assert paths[-3:] == [
            b"/platform/v1/jobs/gone",
            b"/platform/v1/approvals/gone",
            b"/platform/v1/files/gone",
        ]


@pytest.mark.parametrize(("status", "expected"), [(422, 422), (503, 503)])
@pytest.mark.parametrize("creating", [True, False])
async def test_hook_write_preserves_the_kind_of_refusal(
    status: int, expected: int, creating: bool
) -> None:
    async with capture(webhook_status=status) as (client, paths):
        if creating:
            write = client.create_webhook_subscription(
                org_id=ORG,
                url="https://example.org/hook",
                events=["moaref.reward.paid"],
                description=None,
            )
        else:
            write = client.update_webhook_subscription(
                org_id=ORG, subscription_id="whs_review", changes={"events": []}
            )
        with pytest.raises(Problem) as caught:
            await write
        assert caught.value.status == expected
        assert "rejected endpoint details" not in str(caught.value.detail)
        assert len(paths) == 2
