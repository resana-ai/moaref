"""``python -m moaref_api.jobs <name>``: one entry per row of the product doc's background-jobs
table. Every job is idempotent and safe to rerun; Kubernetes runs them as CronJobs with
``concurrencyPolicy: Forbid`` (product doc §4 "background and scheduled jobs").
"""

import sys
from collections.abc import Awaitable, Callable

from moaref_api.db import system_session
from moaref_api.jobs import JobContext, run_job
from moaref_api.services import (
    campaigns,
    exports,
    housekeeping,
    messenger,
    payroll,
    privacy,
    reports,
    review,
    sync,
)
from moaref_api.services import rewards as reward_service


def _system(
    work: Callable[..., Awaitable[int]], *, with_platform: bool = False
) -> Callable[[JobContext], Awaitable[int]]:
    async def job(ctx: JobContext) -> int:
        async with system_session(ctx.sessionmaker) as session:
            return await (work(session, ctx.platform) if with_platform else work(session))

    return job


async def _csv_files(ctx: JobContext) -> int:
    async with system_session(ctx.sessionmaker) as session:
        return await sync.csv_files_due(session, ctx.platform)


JOBS: dict[str, Callable[[JobContext], Awaitable[int]]] = {
    "expire-candidate-invites": _system(housekeeping.expire_candidate_invites),  # hourly
    "remind-candidates": _system(housekeeping.remind_candidates),  # hourly, 72 h after the invite
    "purge-pending-uploads": _system(privacy.retention, with_platform=True),  # hourly
    "ats-csv-files": _csv_files,  # 07:00 daily (weekly connections on Saturdays)
    "ats-health": _system(sync.refresh_health),  # every 15 minutes
    "campaign-tick": _system(campaigns.tick),  # every minute (the worker also runs it)
    "reward-due-scan": _system(reward_service.due_scan),  # 08:00
    "payroll-cutoff": _system(payroll.cutoff),  # 06:00 daily, acts on each org's cutoff day
    "leaderboard": _system(reward_service.refresh_leaderboard),  # every 5 minutes
    "stale-referrals": _system(housekeeping.stale_referrals),  # 09:00
    "hiring-stats-reminder": _system(reports.hiring_stats_reminder),  # daily, acts on the 1st
    "expire-member-invites": _system(housekeeping.expire_member_invites),  # daily
    "forget-bot-updates": _system(messenger.forget_updates),  # daily, past Core's redeliveries
    "usage-report": _system(housekeeping.report_usage, with_platform=True),  # 02:00
    "retention": _system(privacy.retention, with_platform=True),  # 03:00
    "cleanup-files": _system(exports.cleanup, with_platform=True),  # hourly
    "notify-status-changes": _system(review.notify_status_changes),  # the worker runs it too
}


def main(argv: list[str]) -> None:
    if len(argv) != 1 or argv[0] not in JOBS:
        names = "\n  ".join(sorted(JOBS))
        sys.stderr.write(f"usage: python -m moaref_api.jobs <name>\n  {names}\n")
        raise SystemExit(2)
    run_job(argv[0], JOBS[argv[0]])


if __name__ == "__main__":
    main(sys.argv[1:])
