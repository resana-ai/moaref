"""The migrate entrypoint (Argo CD's PreSync Job) on a database of its own: up, down, up."""

import asyncio
import uuid

import asyncpg
import pytest

from moaref_api import migrate

pytestmark = [pytest.mark.integration]


async def _run(url: str, sql: str) -> object:
    connection = await asyncpg.connect(url)
    try:
        return await connection.fetchval(sql)
    finally:
        await connection.close()


def test_migrations_go_up_and_down(
    database_urls: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = database_urls[0].replace("+asyncpg", "")
    name = f"moaref_migrate_{uuid.uuid4().hex[:8]}"
    probe = owner.rsplit("/", 1)[0] + f"/{name}"
    asyncio.run(_run(owner, f'CREATE DATABASE "{name}"'))
    monkeypatch.setenv(
        "MOAREF_DATABASE_URL", probe.replace("postgresql://", "postgresql+asyncpg://")
    )
    version = "SELECT version_num FROM alembic_version"
    try:
        migrate.main([])
        head = asyncio.run(_run(probe, version))
        assert head
        migrate.main(["downgrade", "-1"])
        assert asyncio.run(_run(probe, version)) != head
        migrate.main(["upgrade"])
        assert asyncio.run(_run(probe, version)) == head
    finally:
        asyncio.run(_run(owner, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
