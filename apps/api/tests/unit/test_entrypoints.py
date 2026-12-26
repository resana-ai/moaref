"""Process entrypoints: OpenAPI export, migrate CLI arguments, job runner and the Platform."""

import json
from typing import Any

import pytest

from moaref_api import migrate
from moaref_api.export_openapi import main as export_openapi
from moaref_api.jobs import JobContext, run_job
from moaref_api.main import build_platform
from moaref_api.platform.http import HttpPlatform
from moaref_api.settings import get_settings


def test_export_openapi_prints_the_schema(capsys: pytest.CaptureFixture[str]) -> None:
    export_openapi()
    schema = json.loads(capsys.readouterr().out)
    assert schema["info"]["title"] == "moaref API"
    assert "/v1/me" in schema["paths"]


def test_migrate_refuses_unknown_actions() -> None:
    with pytest.raises(SystemExit):
        migrate.main(["sideways", "head"])
    assert (
        migrate.config("postgresql+asyncpg://x/y").get_main_option("sqlalchemy.url")
        == "postgresql+asyncpg://x/y"
    )


def test_the_platform_is_resana_core() -> None:
    assert isinstance(build_platform(get_settings()), HttpPlatform)


def test_jobs_run_to_completion() -> None:
    seen: list[Any] = []

    async def job(ctx: JobContext) -> int:
        seen.append(ctx.settings.env)
        return 3

    run_job("probe", job)
    assert seen == ["test"]
