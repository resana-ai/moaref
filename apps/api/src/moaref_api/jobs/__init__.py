"""Scheduled jobs: one module per row of the product doc's "background jobs" table.

Each runs as ``python -m moaref_api.jobs.<name>`` from a Kubernetes CronJob
(``concurrencyPolicy: Forbid``, ``timeZone: Asia/Tehran``) and must be idempotent: a rerun after a
crash changes nothing twice.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import anyio
import structlog

from moaref_api.db import SessionMaker, create_sessionmaker
from moaref_api.platform import Platform
from moaref_api.settings import Settings, get_settings
from moaref_common.logs import configure_logging


@dataclass
class JobContext:
    settings: Settings
    sessionmaker: SessionMaker
    platform: Platform


def run_job(name: str, job: Callable[[JobContext], Awaitable[int]]) -> None:
    """Run a job to completion; logs how many items it handled."""

    async def _main() -> None:
        from moaref_api.main import build_platform

        settings = get_settings()
        configure_logging(settings.log_level)
        log = structlog.get_logger().bind(job=name)
        engine, sessionmaker = create_sessionmaker(
            str(settings.database_url),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
        )
        platform = build_platform(settings)
        try:
            handled = await job(JobContext(settings, sessionmaker, platform))
            log.info("job_finished", handled=handled)
        finally:
            await platform.aclose()
            await engine.dispose()

    anyio.run(_main)
