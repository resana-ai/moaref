"""The API over a real PostgreSQL with Row-Level Security, without a Core and without Docker.

Set ``MOAREF_TEST_PG_ADMIN`` (a superuser URL, ``postgresql://…/postgres``) to use a server that is
already running; otherwise the session's PostgreSQL container is used. Who the caller is and what
Core would answer come from the test; everything the product sends to Core is recorded. The same
journeys against a real Core live in ``tests/integration``."""

import asyncio
import os
import secrets
from collections.abc import AsyncIterator, Iterator
from typing import Any, cast

import asyncpg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from moaref_support import PEOPLE

from moaref_api.mcp.tools import CATALOG
from moaref_api.platform.models import Entitlements, OrgMember, OrgRef, PlatformUser, PolicyCheck
from moaref_api.settings import get_settings

ORG = "org_local"
ROLE = "moaref_local_app"
SCOPES = frozenset(scope for _, scope in CATALOG.values()) | {
    "moaref.jobs:write",
    "moaref.members:write",
    "moaref.programs:write",
}


@pytest.fixture(scope="session")
def local_urls(request: pytest.FixtureRequest) -> Iterator[tuple[str, str]]:
    admin = os.environ.get("MOAREF_TEST_PG_ADMIN")
    if not admin:
        admin = request.getfixturevalue("postgres").get_connection_url().replace("+asyncpg", "")
    name = f"moaref_local_{secrets.token_hex(4)}"
    base = admin.rsplit("/", 1)[0]
    owner = f"{base}/{name}".replace("postgresql://", "postgresql+asyncpg://")

    async def run(url: str, *statements: str) -> None:
        connection = await asyncpg.connect(url)
        try:
            for statement in statements:
                await connection.execute(statement)
        finally:
            await connection.close()

    asyncio.run(run(admin, f"CREATE DATABASE {name}"))
    from alembic import command

    from moaref_api.migrate import config

    command.upgrade(config(owner), "head")
    asyncio.run(
        run(
            f"{base}/{name}",
            f"DO $$ BEGIN CREATE ROLE {ROLE} LOGIN PASSWORD '{ROLE}' NOSUPERUSER NOBYPASSRLS; "
            "EXCEPTION WHEN duplicate_object THEN NULL; END $$",
            f"GRANT USAGE ON SCHEMA public TO {ROLE}",
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {ROLE}",
            f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {ROLE}",
        )
    )
    host = owner.split("@", 1)[1]
    yield owner, f"postgresql+asyncpg://{ROLE}:{ROLE}@{host}"
    asyncio.run(run(admin, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))


class RecordingCore:
    """Core as these tests need it: who works here, and a record of what was sent."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []

    def __getattr__(self, name: str) -> Any:
        """Whatever a test does not care about is written down and answered with nothing."""
        if name.startswith("_"):
            raise AttributeError(name)

        async def record(*args: Any, **given: Any) -> None:
            self.sent.append((name, given or {"args": args}))

        return record

    async def authz_check(
        self, *, subject: str, relation: str, object: str, fresh: bool = False
    ) -> bool:
        held = PEOPLE.get(subject.removeprefix("user:"), ("", "", ""))[1]
        return held == "owner" or (held == "member" and relation in ("member", "moaref_referrer"))

    async def org_members(self, org_id: str) -> list[OrgMember]:
        return [OrgMember(user_id=k, name=n, role=r) for k, (n, r, _) in PEOPLE.items() if r]

    async def get_user(self, user_id: str) -> PlatformUser:
        name, _, phone = PEOPLE[user_id]
        return PlatformUser(id=user_id, name=name, phone=phone)

    async def get_org(self, org_id: str) -> OrgRef:
        return OrgRef(id=org_id, name="شرکت آزمایشی پخش")

    async def entitlements(self, org_id: str) -> Entitlements:
        return Entitlements(plan="moaref-local", limits={"programs": -1})

    async def policy_check(self, **asked: Any) -> PolicyCheck:
        self.sent.append(("policy_check", asked))
        return PolicyCheck(decision="allow")

    async def notify(self, notification: Any) -> str:
        self.sent.append(("notify", {"notification": notification}))
        return f"ntf_{len(self.sent)}"

    async def create_grant(self, **_: Any) -> str:
        return f"grt_{secrets.token_hex(4)}"

    async def webhook_subscriptions(self, org_id: str) -> list[dict[str, Any]]:
        return []


@pytest.fixture
def core() -> RecordingCore:
    return RecordingCore()


@pytest.fixture
async def app(
    local_urls: tuple[str, str], core: RecordingCore, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[FastAPI]:
    monkeypatch.setenv("MOAREF_DATABASE_URL", local_urls[1])
    get_settings.cache_clear()
    from moaref_api.main import create_app

    async def decoded(token: str) -> dict[str, Any]:
        """The bearer token of a test is the person, and behind a bar the agent they use."""
        who, _, agent = token.partition("|")
        claims = {"sub": who, "name": PEOPLE[who][0], "scope": " ".join(sorted(SCOPES))}
        return {**claims, "act": {"sub": agent}} if agent else claims

    monkeypatch.setattr("moaref_api.security.decode_token", decoded)
    monkeypatch.setattr("moaref_api.mcp.decode_token", decoded)
    application = create_app(cast(Any, core))
    async with application.router.lifespan_context(application):
        yield application
    get_settings.cache_clear()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers={"Accept-Language": "fa"}
    ) as http:
        yield http
