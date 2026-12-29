# Runbook: rewards and payroll batches

**Signal:** HR asks why a reward is not in this month's payroll file, why they cannot approve one,
or why the file changed. Not a pager alert; answer within one working day — people are waiting for
money they were promised.

## How it works

A hire creates a reward in `pending_probation` with `eligible_at` (probation end, or the date Pazira
reports). The `reward-due-scan` CronJob (08:00 Tehran) moves due rewards to HR's employment check
(**Due today**). HR confirms both people are still employed; a reward approver — never the referrer
and never the person who confirmed employment — approves. On each organisation's
`payroll_cutoff_day` of the Jalali month, `payroll-cutoff` drafts a batch of approved rewards that
are not on hold. Exporting a batch produces a CSV/XLSX with a checksum; exporting again gives the
same file. Reopening a batch makes a new version.

## Common questions

| Question                        | Answer                                                                                                                                           |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| "The approve button is missing" | segregation of duties: the approver referred the person or confirmed the employment; another approver must act                                   |
| "A reward is not in the batch"  | it is on hold (open appeal or an unreviewed conflict-of-interest flag), not yet approved, or it was approved after the cutoff; check its history |
| "The file changed"              | the batch was reopened (`batch_version` + 1); both versions and their checksums are in the batch history and the audit log                       |
| "Someone was paid twice"        | impossible by design: a reward belongs to one batch line; check whether two referrals were made for the same person (duplicate decision)         |
| "The due scan did not run"      | `kubectl -n moaref get cronjob moaref-reward-due-scan` and the last Job's logs; run it by hand (below)                                           |

## Run a job by hand

```bash
kubectl -n moaref create job --from=cronjob/moaref-reward-due-scan reward-due-scan-manual-$(date +%s)
```

Every job is idempotent (keys per reward and per day), so a second run changes nothing.
