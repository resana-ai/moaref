"""Shared fixtures: a real PostgreSQL 18 and a real Resana Core (Testcontainers), migrations, a
non-superuser app role (so Row-Level Security is actually enforced), people signed up in Core and
HTTP clients that call the API with their real access tokens. Nothing is mocked."""

import asyncio
import json
import os
import secrets
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

os.environ.setdefault("MOAREF_DATABASE_URL", "postgresql+asyncpg://unused:unused@localhost:1/x")
os.environ.setdefault("MOAREF_OIDC_ISSUER", "http://localhost:1")
os.environ.setdefault("MOAREF_OIDC_JWKS_URL", "http://localhost:1/.well-known/jwks.json")
os.environ.setdefault("MOAREF_SECRET_KEY", "test-secret-key-test-secret-key-0000")
os.environ.setdefault("MOAREF_ENV", "test")

from moaref_api.platform import Platform
from moaref_api.security import Principal
from moaref_api.settings import get_settings


def _load_script(name: str, filename: str) -> Any:
    """``--import-mode=importlib`` cannot import test modules by package; load a helper once."""
    import importlib.util
    import sys
    from pathlib import Path

    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
        assert spec
        assert spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


realcore = _load_script("moaref_realcore", "realcore.py")

POSTGRES_IMAGE = os.environ.get(
    "TEST_POSTGRES_IMAGE", f"{os.environ.get('MIRROR', 'mirror.gcr.io')}/library/postgres:18-alpine"
)
APP_ROLE, APP_PASSWORD = "moaref_app", "moaref_app"

RESOURCES = (
    "programs", "jobs", "campaigns", "members", "referrals", "me", "rewards", "payroll", "ats",
    "reports", "settings",
)  # fmt: skip
ALL_SCOPES = frozenset(
    {f"moaref.{r}:{a}" for r in RESOURCES for a in ("read", "write")} - {"moaref.reports:write"}
)

# The organisations and people of the test session: key -> (name, organisation, Core role,
# Moaref product roles, verified mobile). They are created once per session through Core's
# sign-up, organisation, invitation, product-role and phone-verification flows.
PEOPLE: dict[str, tuple[str, str | None, str | None, tuple[str, ...], str | None]] = {
    "usr_admin": ("نگار احمدی", "org_test", "owner", (), None),
    "usr_approver": ("مهسا رضایی", "org_test", "employee", ("moaref_reward_approver",), None),
    "usr_recruiter": ("کاوه موسوی", "org_test", "recruiter", (), None),
    "usr_manager": ("مریم کاظمی", "org_test", "hiring_manager", (), None),
    "usr_member": ("رضا کریمی", "org_test", "employee", (), None),
    "usr_member2": ("علی رضایی", "org_test", "employee", (), None),
    "usr_other": ("سارا محمدی", "org_other", "owner", (), None),
    # people being referred: a Resana account with a verified mobile, no organisation
    "usr_sina": ("سینا محمدی", None, None, (), "09123456789"),
    "usr_neda": ("ندا حسینی", None, None, (), "09351112233"),
}
ORG_NAMES = {"org_test": "شرکت آزمایشی", "org_other": "شرکت دیگر"}
# every feature on, no counts in the way of the scenarios (plans: deploy/resana/product.yaml)
BASE_PLAN = "moaref-growth"


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    return "asyncio"


async def _create_app_role(owner_url: str) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(owner_url)
    async with engine.begin() as conn:
        await conn.execute(
            text(f"CREATE ROLE {APP_ROLE} LOGIN PASSWORD '{APP_PASSWORD}' NOSUPERUSER NOBYPASSRLS")
        )
        await conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}"))
        await conn.execute(
            text(
                f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}"
            )
        )
        await conn.execute(
            text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
        )
    await engine.dispose()


@pytest.fixture(scope="session")
def network() -> Iterator[Any]:
    from testcontainers.core.network import Network

    with Network() as net:
        yield net


@pytest.fixture(scope="session")
def postgres(network: Any) -> Iterator[Any]:
    from testcontainers.community.postgres import PostgresContainer

    with (
        PostgresContainer(POSTGRES_IMAGE, driver="asyncpg")
        .with_network(network)
        .with_network_aliases("postgres") as pg
    ):
        yield pg


@pytest.fixture(scope="session")
def database_urls(postgres: Any) -> tuple[str, str]:
    """(owner url, app-role url). Owner runs migrations; the app role is subject to RLS."""
    from alembic import command

    from moaref_api.migrate import config

    owner_url = postgres.get_connection_url()
    command.upgrade(config(owner_url), "head")
    asyncio.run(_create_app_role(owner_url))
    user_part, host_part = owner_url.split("@", 1)
    scheme = user_part.split("://", 1)[0]
    return owner_url, f"{scheme}://{APP_ROLE}:{APP_PASSWORD}@{host_part}"


async def _create_core_database(owner_url: str) -> None:
    import asyncpg

    connection = await asyncpg.connect(owner_url.replace("+asyncpg", ""))
    try:
        await connection.execute("CREATE DATABASE core")
    finally:
        await connection.close()


@pytest.fixture(scope="session")
def core(postgres: Any, network: Any) -> Iterator[Any]:
    """Resana Core from ``platform/core`` with its own database in the same PostgreSQL."""
    asyncio.run(_create_core_database(postgres.get_connection_url()))
    user, password = postgres.username, postgres.password
    with realcore.running_core(
        network, f"postgresql+asyncpg://{user}:{password}@postgres:5432/core"
    ) as running:
        yield running


@dataclass
class World:
    """Real ids of the session's organisations and people, by their test key."""

    core: Any
    orgs: dict[str, str]
    subs: dict[str, str]

    def uid(self, key: str) -> str:
        return self.subs[key]

    def org(self, key: str) -> str:
        return self.orgs.get(key, key)

    def person(self, key: str) -> Any:
        return self.core.people[key]

    def set_plan(self, org: str, plan_id: str) -> None:
        self.core.set_plan(self.core.people["usr_ops"], self.org(org), plan_id)


@pytest.fixture(scope="session")
def people(core: Any) -> World:
    owners = {org: key for key, (_, org, role, *_) in PEOPLE.items() if org and role == "owner"}
    core.sign_up("usr_ops", "آرش نیک‌نام", staff=True)  # Resana operations (Core staff)
    core.sign_up("usr_ops2", "پریسا فرهمند", staff=True)  # a second pair of eyes for purges
    for org, owner_key in owners.items():
        owner = core.sign_up(owner_key, PEOPLE[owner_key][0])
        core.create_org(org, owner, ORG_NAMES[org])
        # created through Moaref's sign-in, so Core installed Moaref; installing is idempotent
        assert "moaref" in core.install(core.orgs[org], owner)
    for key, (name, home, role, product_roles, phone) in PEOPLE.items():
        person = core.people.get(key) or core.sign_up(key, name)
        if home and role and role != "owner":
            owner = core.people[owners[home]]
            core.add_member(core.orgs[home], owner, person, role)
        if home and product_roles:
            core.set_product_roles(
                core.orgs[home], core.people[owners[home]], person, product_roles
            )
        if phone:
            core.verify_phone(person, phone)
    world = World(core, dict(core.orgs), {k: p.sub for k, p in core.people.items()})
    for org in owners:
        world.set_plan(org, BASE_PLAN)
    # the test company is verified, so jobs of its ATS (Kadr) can go on Resana's board
    core.verify_company(
        core.people["usr_admin"],
        core.people["usr_ops"],
        core.orgs["org_test"],
        ORG_NAMES["org_test"],
    )
    return world


@pytest.fixture
def plan(people: World) -> Iterator[Callable[..., None]]:
    """``plan("moaref-free")`` moves the test organisation to that plan for this test."""
    moved: list[str] = []

    def move(plan_id: str, org: str = "org_test") -> None:
        people.set_plan(org, plan_id)
        moved.append(org)

    yield move
    for org in dict.fromkeys(moved):
        people.set_plan(org, BASE_PLAN)


async def _truncate(owner_url: str) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(owner_url)
    async with engine.begin() as conn:
        names = (
            (
                await conn.execute(
                    text(
                        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                        "AND tablename <> 'alembic_version'"
                    )
                )
            )
            .scalars()
            .all()
        )
        await conn.execute(text(f"TRUNCATE {', '.join(names)}"))
    await engine.dispose()


@pytest.fixture
async def clean_db(database_urls: tuple[str, str]) -> AsyncIterator[None]:
    """Empty every table (as the owner, so RLS does not hide rows) before and after a test that
    counts rows, so neither it nor the next module sees someone else's data."""
    await _truncate(database_urls[0])
    yield
    await _truncate(database_urls[0])


@pytest.fixture
async def app(
    database_urls: tuple[str, str], core: Any, people: World, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[FastAPI]:
    """The API wired to the real Core: its OIDC issuer and keys, its Platform API and the
    ``moaref-api`` service account from ``deploy/resana/product.yaml``."""
    for name, value in {
        "MOAREF_DATABASE_URL": database_urls[1],
        "MOAREF_OIDC_ISSUER": core.url,
        "MOAREF_OIDC_JWKS_URL": f"{core.url}/.well-known/jwks.json",
        "MOAREF_PLATFORM_API_URL": core.platform_url,
        "MOAREF_PLATFORM_TOKEN_URL": f"{core.url}/oauth/token",
        "MOAREF_PLATFORM_CLIENT_ID": "moaref-api",
        "MOAREF_PLATFORM_CLIENT_SECRET": "moaref-api-dev-secret",  # Core's test-mode secret
        # what moaref-share presents on /internal (deploy: a shared secret per environment)
        "MOAREF_INTERNAL_TOKEN": secrets.token_urlsafe(32),
        # /mcp as Core's gateway reaches it (the manifest's MOAREF_API_URL) and as tests do
        "MOAREF_MCP_URL": f"{realcore.core_reaches_moaref()}/mcp",
        "MOAREF_MCP_ALLOWED_HOSTS": json.dumps(
            ["test", urlsplit(realcore.core_reaches_moaref()).netloc]
        ),
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    from moaref_api.main import create_app

    application = create_app()
    async with application.router.lifespan_context(application):
        yield application
    get_settings.cache_clear()


@pytest.fixture
def served(app: FastAPI) -> Iterator[str]:
    """Moaref's API on a real port where Core reaches it (``MOAREF_API_URL`` in Core's copy of
    the manifest): another instance of the app with the same settings, so Core's own calls to
    Moaref (the bot hook) go over HTTP, as in production."""
    import threading
    import time

    import uvicorn

    from moaref_api.main import create_app

    server = uvicorn.Server(
        uvicorn.Config(
            create_app(),
            host="0.0.0.0",  # noqa: S104 - Core's container reaches it through the docker host
            port=realcore.served_port(),
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 30
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("Moaref's API did not start for Core")
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{realcore.served_port()}"
    finally:
        server.should_exit = True
        thread.join(15)


@dataclass
class Recorder:
    """What Core sent to the address it knows as Moaref's API, kept by the receiver instead of
    answered by Moaref (receiver.py: records every request, answers 200)."""

    received: Callable[[str], list[dict[str, Any]]]
    url: str  # where it listens, for a setting that names another service's address


@pytest.fixture
def recorder() -> Iterator[Recorder]:
    import threading
    from http.server import ThreadingHTTPServer

    receiver = _load_script("moaref_receiver", "receiver.py")
    server = ThreadingHTTPServer(("0.0.0.0", realcore.served_port()), receiver.Receiver)  # noqa: S104
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield Recorder(
            lambda path: list(receiver.RECEIVED.get(path, [])),
            f"http://127.0.0.1:{realcore.served_port()}",
        )
    finally:
        server.shutdown()
        server.server_close()
        receiver.RECEIVED.clear()


@pytest.fixture
def platform(app: FastAPI) -> Platform:
    """The API's own client of the real Core."""
    client: Platform = app.state.platform
    return client


@dataclass
class Inbox:
    """What reached people through Core since the test started: their in-app notifications
    (the Resana bell), and the SMS and mail Core sent (read from Mailpit)."""

    people: World
    since: float
    used: set[str] = field(default_factory=set)  # code SMS already handed to the test

    def notified(self, key: str, template: str, org: str = "org_test") -> list[dict[str, Any]]:
        from datetime import datetime

        person = self.people.person(key)
        return [
            n
            for n in self.people.core.notifications(person, self.people.org(org))
            if n["kind"] == template
            and datetime.fromisoformat(n["created_at"]).timestamp() >= self.since
        ]

    def texts(self, phone: str) -> list[str]:
        return list(self.people.core.texts(phone, after=self.since))

    def wait_text(self, phone: str, pattern: str) -> str:
        return str(self.people.core.wait_text(phone, after=self.since, pattern=pattern))

    def code(self, phone: str) -> str:
        """The one-time code of the next code SMS Core sends to ``phone`` ("کد رسانا: 123456"):
        each call waits for a message it has not returned before."""
        import re

        pattern = r"(?:کد|code)[^:\n]{0,40}:\s*(\d{6})\b"
        address = f"{self.people.core.e164_digits(phone)}@{self.people.core.sms_domain}"
        text = self.people.core.wait_mail(
            address,
            after=self.since,
            accept=lambda body: bool(re.search(pattern, body)) and body not in self.used,
        )
        self.used.add(text)
        match = re.search(pattern, text)
        assert match
        return match.group(1)

    def mails(self, address: str) -> list[str]:
        return list(self.people.core.mails(address, after=self.since))


@pytest.fixture
def inbox(people: World) -> Inbox:
    import time

    return Inbox(people, time.time() - 1)


type AsUser = Callable[..., Principal]


@dataclass
class Caller:
    """Who the test client is right now: the token and organisation it sends."""

    token: str = ""
    org: str | None = None


@pytest.fixture
def caller() -> Caller:
    return Caller()


@pytest.fixture
def as_user(people: World, caller: Caller) -> AsUser:
    """Switch the authenticated caller to a person signed up in Core:
    ``as_user("usr_member", scopes={...})``; ``agent=`` makes the call through a dynamically
    registered agent client the person consented to (the token carries ``act``)."""

    def switch(
        sub: str = "usr_admin",
        org: str | None = "org_test",
        scopes: frozenset[str] = ALL_SCOPES,
        agent: str | None = None,
    ) -> Principal:
        person = people.core.people[sub]
        scope = " ".join(["openid", "profile", "email", "offline_access", *sorted(scopes)])
        token = people.core.token(person, scope, agent=agent is not None)
        caller.token, caller.org = token, people.org(org) if org else None
        return Principal(
            sub=person.sub, scopes=frozenset(scopes), org_id=caller.org, token=token, agent=agent
        )

    return switch


@pytest.fixture
async def client(
    app: FastAPI, as_user: AsUser, caller: Caller, people: World
) -> AsyncIterator[AsyncClient]:
    """The API in-process with the current caller's real token; ``X-Resana-Org: org_test`` (or
    another test organisation key) is sent as that organisation's real id."""

    async def authenticate(request: httpx.Request) -> None:
        if "authorization" not in request.headers and caller.token:
            request.headers["Authorization"] = f"Bearer {caller.token}"
        org = request.headers.get("x-resana-org")
        if org:
            request.headers["X-Resana-Org"] = people.org(org)
        elif caller.org:
            request.headers["X-Resana-Org"] = caller.org

    as_user()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Accept-Language": "fa"},
        event_hooks={"request": [authenticate]},
    ) as http:
        yield http
