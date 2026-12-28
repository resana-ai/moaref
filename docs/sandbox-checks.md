# Moaref integration checks

Run these checks in a disposable OpenSandbox with Python 3.14 and PostgreSQL 17. Never point the fixtures at live accounts or a production database. The API tests use `uv sync --all-packages --frozen` followed by `uv run --no-sync pytest -q -m "not integration and not llm"`. The recorded run passed 337 tests and deselected 119. No real model invocation was required for these checks.

## Core setup

Install a fresh Core v2 checkout. For the registry checks use commit `ae2e390` with `CORE_PRODUCT_MANIFESTS` pointing to its `deploy/products` directory. Set `CORE_ENV=test`, a new random `CORE_SECRET_KEY` of at least 32 characters, a database URL for a disposable PostgreSQL database, `CORE_PUBLIC_URL=http://localhost:8869` and matching random service credentials in both processes. Keep the same Core key for the lifetime of a database. In the Core checkout run `uv sync --frozen --no-dev`, `uv run resana-core migrate` and `uv run resana-core serve --port 8869`. Verify discovery and JWKS respond before proceeding.

## Gating a referral

1. Configure Mailpit for Core and migrate a separate Moaref database. Give the product a non-superuser runtime role without BYPASSRLS. Enable organisation member enrollment for this check.
2. Sign up a synthetic owner, verify the OTP, create an organisation and install Moaref. Issue an OAuth token through PKCE with the program, job and member scopes. The shared smoke run used the Mailpit-backed helper from Pazira's `apps/api/tests/realcore.py` with `moaref` registered at `http://localhost:3000/api/auth/callback`. Equivalent requests can be made through Core directly.
3. Start Moaref's ASGI lifespan and call the real API with the owner's token and `X-Resana-Org`. Under `/v1`, create a program with a default reward, publish its first terms via `POST /programs/{id}/terms`, activate it and create an open manual role via `POST /jobs`.
4. Read `GET /me` and request `POST /me/share-links` with that job ID. It returned 403 before acceptance. Submit `POST /me/terms/accept` with the program ID and version 1, then repeat the share link request. It returned 201 and a code.
5. Sign up a second synthetic user and verify a mobile by routing test SMS through Core's SMTP gateway into the sandbox mail sink. Send `POST /v1/public/apply/{code}` with the candidate bearer token, a synthetic name and no résumé for this job. The API rejected `consent=false` with 422 and accepted explicit consent with 200. The owner dashboard showed one confirmed referral and the direct channel.
6. Repeat steps 4–5 with a separate referrer invited to the same organisation through Core with the `employee` role. The employee accepts the terms and creates their own link. Obtain the referral ID from the new application. Use authenticated `httpx.AsyncClient` instances with the Moaref API origin as their base URL and `X-Resana-Org` set to this organisation. The owner needs read/write scopes for referrals and rewards. The employee needs `moaref.me:read` and `moaref.me:write`.
7. Call `await advance_to_probation(owner, referral_id, employee)` from [scripts/reward.py](../scripts/reward.py). The employee records the relationship. The owner advances the applicant through review and interview. The API rejects a missing hire date with 422, then creates a `pending_probation` reward for a dated hire. On a separate run with the hiring owner also acting as referrer, PostgreSQL showed a void reward with reason `program_exclusion`.
8. To test the remaining bus path with the complete stack, use `test_kadr_and_pazira_events_follow_a_referral_by_resana_ids` from `apps/api/tests/integration/test_ecosystem_events.py`. Check that mismatched tenant and product references cannot affect rewards and that ambiguous employee matches remain held for HR.

The public English entry is `/en`, Persian is `/` and the English guide is `/en/docs`. The login callback and dashboard returned success in the sandbox. The dashboard compares 7, 30 and 90 calendar days with the immediately preceding equal-length interval, using Tehran dates. The smoke test selected 7 days and verified that the active period changed.

## Share drafts without a model

With the employee's own link and bearer token, send `POST /v1/me/share-links/{id}/drafts` with `{"locale":"fa"}`. In OpenSandbox Core had no model credential. The real route returned reason `unavailable` and three template messages, each naming the job. The separate rules and schema tests are in `apps/api/tests/unit/test_domain_copy.py`. This run exercised availability handling without external generation.

## Daily action lists

Program administrators can review the five reward queues on the dashboard. A hold or attention flag takes priority over the ordinary path. The remaining rewards are grouped by employment checks due in Tehran, eligibility for approval, payroll readiness and upcoming probation deadlines. Select a row to review the actual reward, including its history and permitted actions. No reward state changes when opening the list.

Use the category controls to switch lists and page through four rows at a time. Export counts produces a CSV with category, loaded count and coverage. It contains no names, titles, dates, contact data, URLs, record IDs or amounts. The data comes from up to 100 records per source query. The interface marks an incomplete page and distinguishes inaccessible lists from zero results. For the focused component tests run `pnpm exec vitest run --maxWorkers=1 src/components/daily-actions.test.tsx` from `apps/web` in OpenSandbox. The tests exercise the component with synthetic inputs and do not require live accounts.

## Browser checks

Use Node 24 and the repository's pinned pnpm in an isolated sandbox. From the product root run `pnpm install --frozen-lockfile --filter web...`, then run `pnpm exec tsc --noEmit` in `apps/web`. Start the app there using `pnpm exec next dev -H localhost -p 3660`. In Moaref and Pazira, run `node scripts/brand-assets.mjs` in the same directory before starting Next.

Use Chromium with a clean browser context and a light OS preference. Open both languages at desktop width and Persian at 390 × 844. Check that the document fits the viewport and starts dark. Hover and click the third illustrated object, move away, press Escape, then Space. Inspect the selected stage and its pressed state. Verify that the illustration has no motion button and that reduced motion disables the loop. Open the Referrals menu. Check that the grouped chapters have a search field. Confirm the handbook, AI workflows, integrations and API links have localized destinations, for example `/reference/index.html?lang=fa&section=api`. Close with Escape and visit the guide. The same reference link should appear in the integrations group. Press `/`, search for a section title, try an unmatched query, clear with Escape, select the second illustrated step and expand troubleshooting. Finally choose light mode and navigate again to verify the choice persists.

The [screenshots](media/hire/) are real Next.js pages captured by Playwright in OpenSandbox on 20 December 2026. The browser checks used the Python Playwright driver. The repository includes a matching TypeScript regression test in `apps/web/e2e/workflow.spec.ts`.

The full standalone Next.js production build and separate `tsc --noEmit` run passed on Node 24 in a 1,450 MiB sandbox. The sandbox configuration set Next’s experimental CPU count to one and skipped the duplicate in-build type check. Serve the standalone app on port 3000 with `HOSTNAME=0.0.0.0` and the public origin set to `http://localhost:3000`. Use the same `public` and `.next/static` directories as the built app. In Chromium test both 1440 × 1000 and 390 × 844. Verify Estedad loads for Persian and that the workspace fits without sideways page scrolling.

In the full build, the browser used a fresh Core owner session created through signup and an SMTP-delivered OTP. Visiting `/api/auth/login?returnTo=/dashboard` completed the normal authorization-code and PKCE flow, set the server session and rendered the real API data. The sidebar collapsed and reopened, and the Persian dashboard fit the 390-pixel viewport. See [desktop](media/hire/moaref-workspace.png) and [mobile](media/hire/moaref-workspace-mobile.png) captures.

In a clean dark context, inspect the CSS variables on the root element. Both the public site and the signed-in dashboard should use `#090909` for the canvas, `#121212` and `#1b1b1b` for surfaces, `#2b2b2b` for borders, `#f6f6f6` for text and actions, and `#ababab` for muted text. In the dashboard check that the header has no background image or border, the metric group has a one-pixel rule, and its cells have no corner rounding.

On a 1440-pixel screen the dashboard illustration measured 346 × 274 pixels. Focus a workflow stage, pin it with Space and release with Escape. Verify that there is no play or pause button. Open the [expanded viewer](media/hire/moaref-explore.png), hover over a labeled step and pin it. Inspect the explanation below the illustration and close with Escape. At 390 pixels, reopen it and verify the content fits the dialog width. Close it with the close button.

## Deployment configuration

Set the required variables for a disposable environment and run `docker-compose -f compose.production.yaml config --quiet`. The OpenSandbox run used Compose 2.26.1 and temporary variable values. It validated service configuration and dependencies. No Docker daemon, running production image or live Coolify service was tested here. See [the deployment guide](production-compose.md).

## Core playbook handoffs

Production Compose points `RESANA_WORKFLOWS_URL` at `CORE_PUBLIC_URL` followed by `/copilot`. Set an HTTPS endpoint explicitly to override it. HTTP loopback addresses are accepted for isolated testing. Set the variable to an empty value in a standalone process with no Copilot service. The optional inline chat setting `RESANA_COPILOT_URL` is a fallback when the workflow variable is absent. Each handoff requires a valid Core organisation. Product sign-in alone grants no Core permissions.

In a recruiter dashboard, use `moaref_roles` for the referral catalogue or `channel_review` for a sequence of Kadr jobs, Moaref openings and Ahanroba pools. The optional picker uses up to 100 referable openings with an HTTPS posting. Explicitly select a public title to prefill `#job`. Leave it unset when the title is private. The picker filters contact-like and oversized values. No posting URL or job ID is sent.

Each link opens a review in a new tab without a referrer. Confirm the organisation, language and named playbook. Check that no agent run starts until the operator explicitly requests it in Core. Never put a candidate identifier, private message or contact detail into a URL. The standard links carry only the organisation, locale and playbook. Optional fragments can still appear in browser history.

Inside OpenSandbox, run the following from `apps/web` with workspace dependencies installed.

```bash
node node_modules/vitest/vitest.mjs run --maxWorkers=1 copilot command-palette src/components/daily-actions.test.tsx
node node_modules/typescript/bin/tsc --noEmit
```

### Contextual Copilot in Referrals

Configure `RESANA_WORKFLOWS_URL` with the Core HTTPS address ending in `/copilot` or use a local Core address in OpenSandbox. `RESANA_COPILOT_URL` is the fallback. Sign in as a recruiter with a confirmed active Core membership. Open Referrals in each language and inspect the first header action. The English label is “Copilot · Find referral roles”. Its destination should contain only the Core organisation, current language, `playbook=moaref_roles` and `guidance=actions`. Core asks for the job title separately. Changing list filters must leave the destination unchanged. Opening the link must not execute a playbook. Sign out or remove both environment settings and check that the Core action is absent when unavailable.

In OpenSandbox, run the web project’s `vitest run src/components/copilot-workflows.test.tsx` and `playwright test e2e/workflow.spec.ts` against the local web server. Use synthetic organisations only. Earlier dashboard captures may still show the retired motion control.

### Release checks for agents

In a disposable OpenSandbox, validate `compose.production.yaml` with Docker Compose using temporary values and keep its expanded output private. Run the migration service against a fresh PostgreSQL database. Use separate migration and runtime roles. The API role should have no superuser or row security bypass privileges. Grant usage on the application schema, the required data access on application tables and usage on sequences. Set default privileges as the migration owner for future tables and sequences. Keep the version table under migration control.

The secret for the client-credentials grant comes from `CORE_CLIENT_SECRET_MOAREF_API` in `compose.production.yaml`. Configure `CORE_INTERNAL_URL` for token exchange and the matching `CORE_PUBLIC_URL` issuer. Load the manifest in Core, then verify the API service host `moaref-api:8000` appears in the MCP host allowlist. The POST endpoint must answer at both `/mcp` and `/mcp/` with redirects disabled. Preserve the authorization header.

Use `pytest -q apps/api/tests/unit/test_contracts.py apps/api/tests/unit/test_gateway_routes.py apps/api/tests/unit/test_mcp.py` in OpenSandbox. These route checks exercise the MCP transport and reject an untrusted host. The route test substitutes token verification and checks the missing-bearer challenge separately. Run a separate authenticated delegated call from the intended Core instance before release.
