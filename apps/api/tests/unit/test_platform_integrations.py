"""The one call Moaref makes to a service the organisation connected at Core (``POST
/connectors/{provider}/{action}``, Core v2), against a stub that answers with Core's real shapes
(a tiny HTTP server: no mocking library), and where a person found on the web was found."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from moaref_api.errors import Problem
from moaref_api.platform.http import HttpPlatform
from moaref_api.services import sharing
from moaref_api.settings import Settings

pytestmark = pytest.mark.anyio


class Stub(ThreadingHTTPServer):
    """Core's token endpoint and the connectors route; ``answer`` is the next route answer."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.requests: list[dict[str, Any]] = []
        self.answer: tuple[int, dict[str, Any]] = (200, {})


class Handler(BaseHTTPRequestHandler):
    server: Stub

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        self._send(*self.server.answer)

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length)
        if self.path == "/oauth/token":
            status, answer = 200, {"access_token": "svc", "expires_in": 600}
        else:
            self.server.requests.append(
                {
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": json.loads(body),
                }
            )
            status, answer = self.server.answer
        self._send(status, answer)

    def _send(self, status: int, answer: dict[str, Any]) -> None:
        payload = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


@pytest.fixture
def stub() -> Iterator[Stub]:
    server = Stub()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()


def _platform(stub: Stub) -> HttpPlatform:
    base = f"http://127.0.0.1:{stub.server_port}"
    return HttpPlatform(
        Settings(
            database_url="postgresql+asyncpg://u:p@db/x",
            oidc_issuer=base,
            oidc_jwks_url=f"{base}/jwks",
            secret_key="s" * 40,
            platform_api_url=f"{base}/platform/v1",
            platform_token_url=f"{base}/oauth/token",
        )
    )


async def test_the_companys_channel_post_is_asked_for_the_way_core_v2_takes_it(stub: Stub) -> None:
    platform = _platform(stub)
    stub.answer = (200, {"external_ref": "post_1", "url": "https://t.me/c/1/5", "status": "ok"})
    call: dict[str, Any] = {
        "org_id": "org_1",
        "provider": "telegram",
        "action": "post",
        "arguments": {"text": "We are hiring", "url": "https://moaref.test/jobs/j1"},
    }
    posted = await platform.integration_call(**call, idempotency_key="job-channel:1")
    assert posted == {"external_ref": "post_1", "url": "https://t.me/c/1/5", "status": "ok"}
    (sent,) = stub.requests
    assert sent["path"] == "/platform/v1/connectors/telegram/post"
    assert sent["headers"]["authorization"] == "Bearer svc"
    assert sent["headers"]["x-resana-org"] == "org_1"
    assert sent["headers"]["idempotency-key"] == "job-channel:1"
    assert sent["body"] == {
        "org_id": "org_1",
        "text": "We are hiring",
        "url": "https://moaref.test/jobs/j1",
    }
    # a member's own account is asked for by their id
    await platform.integration_call(**call, user_id="usr_1")
    assert stub.requests[-1]["body"]["user_id"] == "usr_1"
    assert stub.requests[-1]["body"]["personal"] is True
    await platform.aclose()


async def test_nothing_connected_is_none_and_a_refusal_is_a_problem(stub: Stub) -> None:
    platform = _platform(stub)
    call: dict[str, Any] = {
        "org_id": "org_1",
        "provider": "linkedin",
        "action": "share",
        "arguments": {"text": "x"},
    }
    for status in (404, 409):  # v2: no_connection (no API integration, or no bot connected)
        stub.answer = (status, {"code": "CORE_NO_CONNECTION"})
        assert await platform.integration_call(**call) is None
    stub.answer = (422, {"code": "CORE_PROVIDER_REJECTED"})
    with pytest.raises(Problem) as refused:
        await platform.integration_call(**call)
    assert refused.value.slug == "upstream-unavailable"
    await platform.aclose()
    stub.shutdown()
    stub.server_close()
    with pytest.raises(Problem):  # Core cannot be reached at all
        await _platform(stub).integration_call(**call)


def test_where_a_person_was_found_names_the_channel() -> None:
    assert sharing.channel_of("https://www.linkedin.com/in/someone") == "linkedin"
    assert sharing.channel_of("https://ir.linkedin.com/in/someone") == "linkedin"
    assert sharing.channel_of("https://t.me/someone") == "telegram"
    assert sharing.channel_of("https://ble.ir/someone") == "bale"
    assert sharing.channel_of("https://www.instagram.com/someone/") == "instagram"
    assert sharing.channel_of("https://quera.org/profile/someone") == "copy"
    assert sharing.channel_of("not a url") == "copy"
    assert sharing.channel_of(None) == "copy"


async def test_a_policy_check_names_the_content_and_the_run(stub: Stub) -> None:
    platform = _platform(stub)
    stub.answer = (200, {"decision": "allow", "reason": "yes", "approval_id": "apv_1"})
    arguments = {"job_id": "job_1", "note": None}
    check = await platform.policy_check(
        agent="resana.copilot",
        on_behalf_of="usr_1",
        action="moaref.refer_candidate",
        org_id="org_1",
        arguments=arguments,
        run_id="run_1",
    )
    assert (check.decision, check.approval_id) == ("allow", "apv_1")
    (sent,) = stub.requests
    assert sent["path"] == "/platform/v1/policies/check"
    assert sent["body"]["arguments"] == arguments
    assert sent["body"]["run_id"] == "run_1"
    assert "payload" not in sent["body"]
    await platform.aclose()


@pytest.mark.parametrize(("verified", "phone"), [(True, "+989121230001"), (False, None)])
async def test_only_a_verified_mobile_is_taken_as_the_persons_own(
    stub: Stub, verified: bool, phone: str | None
) -> None:
    stub.answer = (
        200,
        {"id": "usr_1", "name": "Negar", "phone": "+989121230001", "phone_verified": verified},
    )
    assert (await _platform(stub).get_user("usr_1")).phone == phone


async def test_fresh_role_check_replaces_both_stale_allow_and_denial(stub: Stub) -> None:
    platform = _platform(stub)

    async def check(*, fresh: bool = False) -> bool:
        return await platform.authz_check(
            subject="user:reviewer", relation="recruiter", object="org:test", fresh=fresh
        )

    try:
        stub.answer = (200, {"allowed": True})
        assert await check()
        assert await check()
        assert len(stub.requests) == 1
        stub.answer = (200, {"allowed": False})
        assert not await check(fresh=True)
        assert not await check()
        assert len(stub.requests) == 2
        stub.answer = (200, {"allowed": True})
        assert await check(fresh=True)
        assert await check()
        assert len(stub.requests) == 3
    finally:
        await platform.aclose()
