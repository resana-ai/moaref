# 9. Python services, not Go

- Status: accepted
- Date: 2026-10-22

## Context

The product doc draws `moaref-api` and `moaref-share` as Go services. The engineering handbook's
product template, which every hire product starts from (Moaref, Pazira, Fori), is FastAPI on Python
3.14 with async SQLAlchemy, Alembic, `moaref_common` and one CI pipeline.

## Decision

Both services are Python: `apps/api` (FastAPI, also the MCP server, the worker and the CronJobs)
and `apps/share` (FastAPI, Pillow cards, QR). The intake, sync and rewards "modules" of the doc are
packages inside the API, as the doc already suggests ("module ← `moaref-api`").

## Consequences

One toolchain (uv, ruff, mypy `--strict`, pytest) and one set of libraries for the three products;
engineers move between them freely. The redirect is the only latency-sensitive route: it answers
from an in-process cache of link data (60 s, filled from the API's internal route, served stale
while the API is unreachable) and only buffers the click in Valkey (ADR 0010), so a warm redirect
touches neither the API nor PostgreSQL. If it ever needs more, `moaref-share` is small enough to
rewrite without touching the API.
