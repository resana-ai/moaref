# Developing Moaref

[Product overview](README.md) · [Installation](docs/guide/en/deployment.md) · [API and tool inventory](docs/guide/en/interfaces.md)

## About Moaref

Moaref runs an employee referral program end to end. An employee shares a personal link or refers a friend directly; the friend applies in two minutes on a phone and can follow their own status; HR reviews with duplicate and conflict-of-interest checks; and the reward reaches payroll after probation, under rules every referrer accepted in advance. Each figure on a reward page is a reward on record, never an estimate.

| | |
| --- | --- |
| **Who uses it** | Employees who refer, the friends they refer, the HR and talent teams who review referrals, and the finance or payroll people who approve and pay rewards. |
| **Where it fits** | Moaref is a source of candidates for the Resana Hire Stack. Jobs come from Kadr or from Core's postings, referrals go into the hiring pipeline, and status flows back: a hire in Kadr and a passed probation in Pazira are what make a reward due. |
| **On its own** | Moaref needs no applicant tracking system: jobs can be entered by hand or from a CSV file, and referrals can be delivered by signed webhook, email or CSV. |
| **Built with** | Python 3.14 and FastAPI, Next.js 16 and React 19, PostgreSQL, Kafka-compatible events, and Helm charts for Kubernetes. |
| **Program and rules** | several programs, reward rules in Toman (probation, both still employed, exceptions, ownership window), versioned terms every referrer accepts |
| **Jobs and campaigns** | jobs by hand, CSV, Kadr or Core postings; a reward per job; campaigns with a window and a multiplier or bonus, announced to members |
| **Sharing** | a personal short link per job, square and story cards with a QR code, ready-made text for Bale, Telegram and WhatsApp; clicks, form starts and referrals per link and channel |
| **Bale and Telegram bot** | the organisation connects its own bot in Settings → Bots (Core keeps the token); jobs, quick referral, my link, my referrals, my rewards — the same rules as the portal. Core signs every update it forwards; replies go back through the same connection. **Not yet:** member notices go out as in-app, email and push only, until Core can send a notice through an organisation's bot |
| **The friend's side** | a light referral page (`/apply/<code>`), invitations for direct referrals, explicit consent, résumé pre-fill, a status page the friend controls |
| **Duplicates and fairness** | the verified mobile decides who referred first (an equal email is only a hint for HR), relationship declaration, conflict-of-interest flags that block progress until reviewed, the referrer's name visible to HR only |
| **Review and sync** | review queue, status board, notes, undo for ten minutes; delivery to Kadr, Core, a signed webhook, email or CSV, and status back from any of them |
| **Rewards and payroll** | rewards on hire, the employment check after probation, approval with segregation of duties, Jalali-month payroll batches (CSV/XLSX, column mapping, checksum), appeals, an opt-in leaderboard |
| **Reports** | participation, funnel, referral share of hires, days to hire, reward cost per hire, channels; groups under ten people are never shown |
| **Connected, never required** | hires and stages from Kadr, Fori (with the first working day from Fori's API) or Core, probation from Pazira; an erased account or a closed organisation stays gone; MCP tools for agents (outward and critical actions need a person) |

## What it does

Moaref runs an employee referral program from the shared link to the paid reward. It connects to Resana Core for identity, organisations, messages, files, billing and the audit log, and on the Resana Hire Stack every page starts with Resana Copilot.

### Copilot beside the work

Copilot is on every page: an ask bar with questions that fit the page, a "Brief me on this page" chip, and a chat that opens beside the work. It shows each step it takes, and anything that changes something waits for a yes.

### Program and rules

Several programs, reward rules in Toman (probation, both still employed, exceptions, ownership window), and versioned terms every referrer accepts.

### Jobs and campaigns

Jobs by hand, CSV, Kadr or Core postings; a reward per job; campaigns with a window and a multiplier or bonus, announced to members. The summary employees and their friends read can be drafted with AI from the job's own fields.

### Sharing

A personal short link per job, square and story cards with a QR code, and ready-made text for Bale, Telegram and WhatsApp, with clicks, form starts and referrals per link and channel. A Bale and Telegram bot offers jobs, quick referral, my link, my referrals and my rewards under the same rules as the portal.

### The friend's side

A light referral page (`/apply/<code>`), invitations for direct referrals, explicit consent, résumé pre-fill, and a status page the friend controls.

### Duplicates and fairness

The verified mobile decides who referred first (an equal email is only a hint for HR), a relationship declaration, conflict-of-interest flags that block progress until reviewed, and the referrer's name visible to HR only.

### Review and sync

A review queue, a status board, notes, and undo for ten minutes; delivery to Kadr, Core, a signed webhook, email or CSV, and status back from any of them. A referral opens with an AI read of where it stands and the recruiter's next step (never a judgement of the person), and an AI classifier sorts recruiter notes into positive signal, concern, next step and context.

### Rewards and payroll

Rewards on hire, the employment check after probation, approval with segregation of duties, Jalali-month payroll batches (CSV/XLSX, column mapping, checksum), appeals, and an opt-in leaderboard.

### Reward forecast

`/rewards/forecast` shows what was paid, what is owed now and what comes due as probations end, by Jalali month, with the part a hold stops. Every figure is a reward on record; nothing is estimated.

### Reports

Participation, the funnel, the referral share of hires, days to hire, reward cost per hire and channels; groups under ten people are never shown. "Explain this" reads the report's own numbers and says what stands out.

### Connected, never required

Hires and stages come from Kadr or Core and probation from Pazira; agents get MCP tools, and outward and critical actions need a person.

## Architecture

| App          | Stack                                                                                       | Image                           |
| ------------ | ------------------------------------------------------------------------------------------- | ------------------------------- |
| `apps/web`   | HR panel, employee portal and the friend's pages — Next.js 16 (RTL, fa/en, light/dark), `@resana/ui` | `ghcr.io/resana-ai/moaref/web`   |
| `apps/api`   | Python 3.14, FastAPI, SQLAlchemy 2.1, PostgreSQL 18 (RLS), MCP server, bot hooks, outbox      | `ghcr.io/resana-ai/moaref/api`   |
| worker       | same image as the API: outbox relay, Kafka consumers, ATS deliveries, short loops; CronJobs for the daily jobs | `ghcr.io/resana-ai/moaref/api`   |
| `apps/share` | `moaref-share`: `/r/<code>` redirects with click counting, Open Graph previews, cards, QR    | `ghcr.io/resana-ai/moaref/share` |

Decisions are recorded in [docs/adr](docs/adr/README.md); the Kubernetes layout is in
[docs/media/deployment.png](docs/media/deployment.png).

## Quick start

Requirements: Docker with Compose, `make`. Inside Iran set `MIRROR` to the Harbor proxy; behind a
TLS-intercepting proxy set `CA_BUNDLE` to its CA file so image builds can download through it.

```bash
make dev           # the whole product with Resana Core: http://localhost:3000 (API :8000, Core :8080, Grafana :3001, Mailpit :8025)

# In a second terminal, only on a disposable development database
make seed-demo     # fictional Persian demo data, through Resana Core and Moaref's API
make token WHO=admin   # TOKEN=… and ORG=… of a seeded person, for curl
```

The stack runs Resana Core from `platform/core`. The upstream version and its reviewed
[local patch](platform/core-local.patch) are recorded in `platform/core/VENDOR.json`.
Run `bash platform/check-core.sh` to verify the patched tree and reproduce the upstream
tree. This is the same check CI runs. The sign-in flow uses this instance,
so "Sign in with Resana" is Core's own sign-in page. The seed signs the demo people up there; sign
in with `<username>@moaref.localhost` and the password `Moaref-Demo-Pass-2026` (the story of an
online store of 280 people in Tehran; names and numbers are fictional). Every mail and SMS of the
stack, sign-in codes included, lands in Mailpit.

| Username                                | Who                        | Sees                                                       |
| --------------------------------------- | -------------------------- | ---------------------------------------------------------- |
| `admin`                                 | HR lead, program admin     | everything; cannot approve rewards (segregation of duties) |
| `approver`                              | HR manager                 | rewards waiting for approval, payroll batches              |
| `recruiter`                             | recruiter                  | referrals, review queue, notes; no costs                   |
| `manager`                               | hiring manager             | referrals for their jobs, without the referrer's name      |
| `reza`, `ali`, `zahra`, `hamid`, `leila` | employees                 | the portal: jobs, my link, my referrals, my rewards        |
| `tara`                                  | a friend                   | the referral page from a link (`/apply/<code>`)            |

`ops@moaref.localhost` is Resana operations (Core's console: plans, company verification).

For development without Docker: `make install`, then `uv run python -m moaref_api`,
`uv run python -m moaref_api.worker`, `uv run python -m moaref_share` and `pnpm --filter web dev`.

## Resana Hire Stack

Moaref is one of the products on Resana Core v2, vendored at [`platform/core`](platform/core). The
product's own manifest, [`deploy/resana/product.yaml`](deploy/resana/product.yaml), is how it
registers (scopes, OIDC clients, plans, notifications and the class of every MCP tool); Core loads
it at start-up. Referrals go into hiring as applications on Core's board, and Moaref follows Kadr,
Fori and Pazira events by their published contracts, so a referral's status and reward eligibility
move when the person is hired or passes probation. Decisions: [ADR 0019](docs/adr/0019-resana-hire-stack.md),
[ADR 0020](docs/adr/0020-features-that-need-the-old-core.md).

What needs the first Core (the old `kadr_platform`) and not Core v2 is off by default, and the
product starts and passes its tests without it: the browser companion (`MOAREF_COMPANION` in the web
app, `MOAREF_COMPANION_TOOLS` in the API), sharing a job on a member's own LinkedIn (`share_job`
answers `service-not-connected`) and the brand colour read from Core's public appearance endpoint.
Requests to Core v2: [`docs/integration-requests.md`](docs/integration-requests.md). The
[`ecosystem/`](ecosystem/README.md) bundle (0.5.0) describes the first stack on that Core and is
kept for reference; it does not describe Core v2.

### Resana Copilot

On the stack, the copilot acts in Moaref for the person: it lists the referable jobs, hands out their share link with a ready Persian post, and refers someone after their approval. People the shared Core knows as members of the company join the referral program on first use (`MOAREF_ORG_MEMBERS_JOIN`), the tools accept the job's id from Kadr, Core or Fori, and an automation can follow every new referral. Every screen has a command menu behind ⌘K / Ctrl+K, with a field in the top bar that opens it: it jumps to any page, and on the stack (`RESANA_COPILOT_URL`, set by the stack's compose overlay and `values-ecosystem.yaml`) it also hands a question to Resana Copilot with this product's context. Standalone installs keep the page jump and never mention the copilot. When a company turns on its brand color in Core's workspace settings, this app uses it for buttons, links and the active item in light and dark mode (read from `/platform/v1/public/orgs/{org_id}/appearance` on Core, `RESANA_CORE_URL` or the OIDC issuer), and everything the app lists can be exported from Core's Export Center as Excel, CSV, PDF or JSON. See [Resana Copilot](ecosystem/README.md#resana-copilot--one-ai-agent-across-the-products).

## Configuration

Every API setting is an environment variable (`.env.example` lists them all; secrets come from
Vault in staging and production).

<!-- config:start -->
| Variable | Default | Meaning |
|---|---|---|
| `MOAREF_ENV` | `'dev'` | stricter checks in staging and prod |
| `MOAREF_ROOT_PATH` | `'/api'` | HTTPRoute rewrites /api → / |
| `MOAREF_PUBLIC_URL` | `'https://moaref.resana.ai'` | links in messages and events |
| `MOAREF_DATABASE_URL` | `required` | postgresql+asyncpg://… |
| `MOAREF_DB_POOL_SIZE` | `Field(default=10, ge=1, le=100)` | of one process: (pool + overflow) x processes stays below the database's max_connections |
| `MOAREF_DB_MAX_OVERFLOW` | `Field(default=5, ge=0, le=100)` |  |
| `MOAREF_REDIS_URL` | `None` | Valkey; idempotency keys, caches, short-lived state |
| `MOAREF_KAFKA_BOOTSTRAP` | `None` | None disables the outbox relay and consumers (local runs) |
| `MOAREF_OIDC_ISSUER` | `required` | Resana identity ("Sign in with Resana") |
| `MOAREF_OIDC_JWKS_URL` | `required` | signing keys of the identity provider |
| `MOAREF_OIDC_AUDIENCE` | `'moaref'` | expected `aud` of access tokens |
| `MOAREF_PLATFORM_API_URL` | `'https://core.resana.ai/platform/v1'` | Core Platform API |
| `MOAREF_PLATFORM_TOKEN_URL` | `None` | client-credentials token endpoint of identity |
| `MOAREF_PLATFORM_CLIENT_ID` | `'moaref-api'` | service client of this product (deploy/resana) |
| `MOAREF_PLATFORM_CLIENT_SECRET` | `''` | from Vault |
| `MOAREF_ORG_MEMBERS_JOIN` | `False` | the shared Core's organisation members join the referral program on first use, no invite |
| `MOAREF_GATEWAY_BASE_URL` | `None` | where Core's product gateway reaches this API |
| `MOAREF_PLATFORM_TIMEOUT_SECONDS` | `5.0` | per call to Core |
| `MOAREF_SECRET_KEY` | `required` | HMAC contact keys and field encryption (Vault in staging/prod) |
| `MOAREF_REWARD_LIMITS_TOMAN` | `LIMITS['reward']` | least and most toman of one reward an assistant may set; a person only gets a warning |
| `MOAREF_OTEL_ENDPOINT` | `None` | OTLP/HTTP, e.g. http://otel-collector:4318 |
| `MOAREF_LOG_LEVEL` | `'INFO'` | DEBUG, INFO, WARNING, ERROR |
| `MOAREF_CORS_ORIGINS` | `[]` | browsers call the API through the web BFF, so usually empty |
| `MOAREF_MCP_ALLOWED_HOSTS` | `['moaref.resana.ai', 'moaref-api.moaref.svc', 'moaref-api.moaref.svc:8000', 'localhost', 'localhost:8000', 'api:8000', 'test']` | Host headers the MCP endpoint accepts (DNS-rebinding protection) |
| `MOAREF_MCP_URL` | `None` | public URL of /mcp (RFC 9728); unset: the request's own |
| `MOAREF_APPEAL_REVIEW_DAYS` | `Field(default=7, ge=1, le=30)` | target in Tehran calendar days |
| `MOAREF_AUTHZ_CACHE_SECONDS` | `60` | cache of Core authorisation answers |
| `MOAREF_SHARE_URL` | `None` | short links, cards and QR codes are served by moaref-share under this origin (/r, /c, /q) |
| `MOAREF_WEB_URL` | `None` | moaref-web origin for links in messages; default public_url |
| `MOAREF_INTERNAL_TOKEN` | `''` | shared secret of moaref-share's internal calls (link lookup, click batches); Vault in prod |
| `MOAREF_CLICKHOUSE_URL` | `None` | click analytics at scale; Postgres link_events otherwise |
| `MOAREF_RATE_LIMITS` | `True` | false: no per-user, org or IP rate limits (CI's contract fuzzing); refused in staging and prod |
| `MOAREF_AI_ENABLED` | `True` | share-message and announcement drafts from Core's AI layer; false: ready-made texts only |
| `MOAREF_CONNECT_KADR` | `True` | kadr.job.*, kadr.application.*, kadr.candidate.hired |
| `MOAREF_CONNECT_FORI` | `True` | fori.application.*, fori.candidate.hired |
| `MOAREF_FORI_API_URL` | `None` | a Fori hire's first working day (fori.hires:read); unset: the day of the hire |
| `MOAREF_CONNECT_PAZIRA` | `True` | pazira.probation.ended, pazira.new_hire.withdrawn |
| `MOAREF_CONNECT_AHANROBA` | `True` | pool hand-off fields in moaref.referral.status_changed |
| `MOAREF_COMPANION_TOOLS` | `False` | browser companion (old Core only): refer_candidate takes a person found on the web (ADR 0020) |
<!-- config:end -->

`moaref-share` reads its own `MOAREF_SHARE_*` variables: `API_URL` and `INTERNAL_TOKEN` (the same
value as the API's `MOAREF_INTERNAL_TOKEN`), `WEB_URL` (where `/apply/<code>` lives), `SHARE_URL`
(its public origin), `SECRET_KEY` (daily visitor hashes), `REDIS_URL` (click buffer and rate limits
shared by all pods), `LOOKUP_CACHE_SECONDS` (60: a revoked link stops within this time),
`CLICK_FLUSH_SECONDS` and `CLICK_BATCH` (10 s or 1,000 events per batch) and
`REDIRECTS_PER_MINUTE` (60 per visitor and link).

## API, MCP and events

- REST: `/api/v1`, OpenAPI at `/api/docs` and `/api/redoc`; [`apps/api/openapi.json`](apps/api/openapi.json)
  is attached to every release. Errors are RFC 9457 problems, lists use cursor pagination, writes
  take `Idempotency-Key` and `If-Match`, the organisation comes from `X-Resana-Org`.
- MCP: `/api/mcp` (Streamable HTTP), published by Core's gateway as `moaref.<tool>`. Every tool has
  an authority class (`read`, `write`, `outward`, `critical`), MCP annotations and input and output
  schemas. An agent's `write` and `outward` calls go by Core's `/policies/check`: they wait for the
  person's approval unless the person let the agent act within limits. The approval card shows only
  the candidate's initials and masked mobile, and the person can edit only the endorsement and the
  note. Tokens come from Core; a request without one gets 401 with the RFC 9728 metadata URL
  ([ADR 0018](docs/adr/0018-mcp-through-cores-gateway.md)).
- [Using the referral board, reward receipts and appeals](docs/employee-receipts.md)
- MCP tools: [`docs/agent-actions.md`](docs/agent-actions.md) lists every tool with its class, the
  page actions behind it and why some actions have none. Each tool is in the manifest's `tools:`.
  `python scripts/agent_actions.py` writes both; a test compares them with the API's routes.
  `outward` tools (an SMS, a message, a post, an open job) wait for a person's yes. None is
  `critical`: approving a reward, exporting payroll and deciding a duplicate need a person, and
  `open_person_step` returns the page.

- Events: CloudEvents through a transactional outbox; JSON Schemas in
  [`contracts/events/`](contracts/events).

## Tests

```bash
make test          # unit + integration (Testcontainers, PostgreSQL 18) + contract (Schemathesis)
make e2e           # Playwright + axe in fa/en, desktop and mobile, against the compose stack
make lint          # ruff, mypy --strict, ESLint, tsc, Prettier
```

Coverage gate: 85% for the API. Lighthouse budgets in `apps/web/lighthouserc.json`; k6 smoke in
[`load/smoke.js`](load/smoke.js).

## Deploy

Every merge to `main` updates a release-please PR; merging it publishes signed multi-arch images
(SBOM, SLSA provenance, cosign) to GHCR and the Helm chart to `oci://ghcr.io/resana-ai/charts/moaref`,
then opens a staging PR in `resana-ai/gitops`. Production is promoted with the `promote` workflow and
rolls out as an Argo Rollouts canary guarded by the SLOs. The chart is in
[`deploy/helm/moaref`](deploy/helm/moaref) and builds on the `resana-service` library chart.

## Observability

OpenTelemetry traces (OTLP/HTTP), JSON logs with `trace_id` and no personal data, Prometheus RED
metrics, a Grafana dashboard in `deploy/helm/moaref/dashboards/` and SLOs as code (Sloth) whose
alerts link to [runbooks](docs/runbooks/README.md).

## Security and privacy

Threat model: [docs/threat-model.md](docs/threat-model.md). Tenant isolation with PostgreSQL
Row-Level Security, tokens only on the server, signed images verified at admission, secrets from
Vault, data subject requests answered through Core. Report vulnerabilities privately (see
`SECURITY.md` in `resana-ai/.github`).

## Contributing

Conventional Commits (`feat(api): …`), squash merge, one approval (two for `deploy/`). Run
`pre-commit install` once. See the pull request template for the checklist.

## License

Proprietary © Resana AI. `packages/ui` and `deploy/helm/resana-service` are Apache-2.0.
