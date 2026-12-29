# Runbook: referrals not reaching the ATS

**Signal:** HR sees a connection turn _failing_ in **Settings → ATS** (in-app and email message
`moaref.connection_failing`), or a referral shows "delivery failed". Not a pager alert: a late
delivery delays a review by hours, it never loses a referral.

## How deliveries work

Every confirmed referral becomes a `Delivery` row for the organisation's connection (`kadr`,
`core`, `webhook`, `email`, `csv` or `none`). The worker sends due deliveries every 5 seconds and
retries with exponential backoff for 24 hours; after that the delivery is `failed`, the referral's
ATS state is `failed` and program admins get `moaref.delivery_failed` once. The `ats-health`
CronJob (every 15 minutes) grades each connection from the last day's deliveries: _healthy_ (< 10%
troubled), _degraded_ (< 50%), _failing_.

## 1. Look

- The connection page shows `last_error` and the latest deliveries with their attempts.
- Logs: `{service_name="moaref-api"} | json` filtered by the `connection_id` or the referral id.
- For webhooks, ask the customer for their receiver's logs; our requests carry `Idempotency-Key` and
  `Resana-Signature: t=…,v1=…` (also sent as `X-Moaref-Signature`).

## 2. Common causes

| `last_error`                          | Cause                                          | Action                                                                                  |
| ------------------------------------- | ---------------------------------------------- | --------------------------------------------------------------------------------------- |
| `401` / `403` from the receiver       | the customer rotated or lost the secret        | HR rotates the secret (**Rotate secret**) and gives the new one to the receiver's owner |
| `signature` rejected                  | receiver checks the wrong header or clock skew | point them to the `Resana-Signature` format; the timestamp tolerance is 5 minutes       |
| timeouts / `5xx`                      | the receiver is down                           | nothing on our side; retries continue for 24 hours                                      |
| `candidate grant missing` (core/kadr) | the candidate revoked consent                  | expected: the referral is withdrawn; no retry                                           |

## 3. Recover

- After the receiver is fixed, HR retries failed deliveries from the connection page
  (`POST /v1/ats-connections/{id}/deliveries/{delivery_id}/retry`); the same `Idempotency-Key` is
  reused, so a receiver that did get the first attempt sees a duplicate it can ignore.
- **Send test** (`POST /v1/ats-connections/{id}/test`) sends made-up data to confirm the fix.
- For a long outage, the connection can be switched to `csv` temporarily; HR downloads the daily
  file instead.

## Set aside

An event, answer or audit entry that the receiver refuses for good (Core answers 403, 404 or 422, or it is too large for Kafka) is set aside so that the others go on. It keeps its content and a mark in the column `refused` of `outbox`. While Core or Kafka is away nothing is set aside: the rows wait and are sent in order when it is back.

| Mark       | What it is                                      | State                                                                                                    | Alert                          |
| ---------- | ----------------------------------------------- | -------------------------------------------------------------------------------------------------------- | ------------------------------ |
| `entry`    | anything else                                   | closed until you send it again                                                                           | `MoarefOutboxRefused` (ticket) |
| `deletion` | about the deletion or export of a person's data | a request, or our answer to it, stays open and is tried again every minute; an audit entry waits for you | `MoarefDeletionOpen` (page)    |

`MoarefOutboxWaiting` (page) rings when a row without a mark waits too long, `MoarefOutboxMeasureMissing` (ticket) when nobody measures. The API reads the numbers from the database (`moaref_outbox_refused`, `moaref_outbox_oldest_waiting_seconds`), so they survive a restart.

Find the rows:

```sql
SELECT id, topic, key, refused, created_at, published_at IS NULL AS open
FROM outbox WHERE refused IS NOT NULL ORDER BY created_at;
```

The reason is in the log of the time, under the id of the row. Remove the cause first (the company removed the product, a scope is missing, a fault in our code). Then send the row again:

```sql
UPDATE outbox SET refused = NULL, published_at = NULL WHERE id = '...';
```

If it is refused again, the mark comes back. Never delete a row with the mark `deletion`: the person's request is not finished. If the company no longer exists in Core, write that down with the ticket and clear the mark.

The topic `incoming` holds events of the bus that could not be handled five times. They are handled again here and never go on the bus.

Before you go back to the version without the mark, finish the open rows: the step back closes the rows only this version can work on, and keeps them.
