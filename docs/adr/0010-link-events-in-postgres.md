# 10. Link events in PostgreSQL through a Valkey buffer, ClickHouse later

- Status: accepted
- Date: 2026-10-22

## Context

The doc stores clicks in ClickHouse. A customer of the story (280 people) produces a few thousand
link events a month; a busy one, a few hundred thousand. Running ClickHouse per environment for
that is a second database to secure, back up and upgrade.

## Decision

`moaref-share` counts a click once per visitor per day (a daily-salted hash; no IP is stored),
pushes it to a capped Valkey list and flushes batches every `click_flush_seconds` or `click_batch`
events to the API's internal route (`POST /internal/link-events`, service token), which writes
`link_events` in PostgreSQL. If the API or the database is down the buffer keeps the events; the
redirect never waits for storage. Reports aggregate `link_events` per link, channel and day.

## Consequences

No extra datastore; tenant isolation and retention work like every other table (RLS, the
`retention` job). The cut-over point is measured, not guessed: when `link_events` passes about
50 million rows or the channel report's p95 passes 500 ms, the flush target becomes ClickHouse and
the API reads aggregates from it; `moaref-share` does not change.
