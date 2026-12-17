"""``python -m moaref_api.jobs.schedule``: every scheduled job of this product, for a deployment
without Kubernetes. The Helm chart runs the same list as CronJobs; a test keeps the two equal."""

from moaref_common.cron import Job, main

JOBS = (
    Job("expire-candidate-invites", "7 * * * *", ("moaref_api.jobs", "expire-candidate-invites")),
    Job("remind-candidates", "17 * * * *", ("moaref_api.jobs", "remind-candidates")),
    Job("purge-pending-uploads", "27 * * * *", ("moaref_api.jobs", "purge-pending-uploads")),
    Job("cleanup-files", "37 * * * *", ("moaref_api.jobs", "cleanup-files")),
    Job("ats-health", "*/15 * * * *", ("moaref_api.jobs", "ats-health")),
    Job("ats-csv-files", "0 7 * * *", ("moaref_api.jobs", "ats-csv-files")),
    Job("reward-due-scan", "0 8 * * *", ("moaref_api.jobs", "reward-due-scan")),
    Job("payroll-cutoff", "0 6 * * *", ("moaref_api.jobs", "payroll-cutoff")),
    Job("stale-referrals", "0 9 * * *", ("moaref_api.jobs", "stale-referrals")),
    Job("hiring-stats-reminder", "30 9 * * *", ("moaref_api.jobs", "hiring-stats-reminder")),
    Job("expire-member-invites", "45 1 * * *", ("moaref_api.jobs", "expire-member-invites")),
    Job("forget-bot-updates", "50 1 * * *", ("moaref_api.jobs", "forget-bot-updates")),
    Job("usage-report", "0 2 * * *", ("moaref_api.jobs", "usage-report")),
    Job("retention", "0 3 * * *", ("moaref_api.jobs", "retention")),
)

if __name__ == "__main__":
    main(JOBS)
