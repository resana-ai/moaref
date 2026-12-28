# 17. Erasures and closures leave tombstones; partner events follow the partners' contracts

- Status: accepted
- Date: 2026-12-09

## Context

Resana Core's contract asks every product to do three things. When Core erases an account it
announces `core.user.deleted`; the product erases the person within 30 days, idempotently, and
answers the `core.dsr.requested` that comes with it on `POST /platform/v1/dsr/{id}/result`. When an
owner closes an organisation, Core closes its board jobs (`core.job.closed`, reason `org_closed`)
and announces `core.org.closed`; the organisation then gets 404 from Core. A product calling another
product's API asks Core for a short token with `client_credentials` and `audience=<product>`, and
gets only the scopes the target's manifest accepts from it (`accepts_from`).

Moaref follows Kadr, Fori and Pazira through their events (`docs/product.md`, events table). Those
events name applications by each product's own id. Kadr's and Fori's hire events carry only that
id, and Pazira names a hire by `source_ref` `{product, ref_id}`. Fori's `fori.job.published` carries
no title. The same opening reaches Resana's board as `core.job.published` (product `fori`) with its
title, and Moaref already lists board jobs.

## Decision

- **Tombstones.** `erased_users` (user id, when, counts) and `closed_orgs` (tenant id, when) are
  global tables (no RLS, ids and dates only). Each is written in the same transaction as the
  erasure or closure it records. They are checked by:
  - every authenticated request: a token of an erased account gets 401 `invalid_token`, and any
    request for a closed organisation gets 404 `org_closed`, as at Core;
  - the MCP endpoint;
  - public links, invitations and status pages (410);
  - the consumer: events for a closed organisation are recorded and dropped, except its own
    closure, the job closures Core sends with it, and erasure requests;
  - the scheduled jobs (usage billing, CSV pickups) and the bot hook.
- **Erasure.** On `core.user.deleted` Moaref writes the tombstone first, then erases the person in
  every organisation as a DSR erasure, and stores the counts on the tombstone. A replay is a
  duplicate in `processed_events`. A second announcement finds the tombstone and changes nothing.
  The `core.dsr.requested` that follows is answered with counts only.
- **Closure.** On `core.org.closed`, once:
  - suggested jobs go and other jobs close;
  - programs pause and campaigns are cancelled;
  - share links, invite links and bot connections are revoked;
  - pending ATS deliveries are cancelled.

  The rows stay, for the audit trail and payroll records. Jobs Core closed with reason `org_closed`
  close without telling link holders. Nothing is announced.

- **Partner contracts.** The schemas of the partner events Moaref handles are copied, with their
  provenance, into `contracts/events/consumed/`. The integration tests publish partner events on
  the real bus only after validating them against those contracts. A unit test keeps the handled
  partner events and the copied contracts equal.
- **Partner ids.**
  - A Kadr or Fori event links its application id to the referral by `resana_application_id` (the
    board application Moaref delivered to), by the id Moaref delivered under, or by `referral_ref`
    in the same organisation.
  - Moaref keeps that id on the referral as `ats.kadr_application_id` or
    `ats.fori_application_id`, so the hire event, and Pazira's `source_ref`, find the referral.
- **Fori's openings** are listed from Resana's board (`core.job.*`). Moaref does not consume
  `fori.job.published` and `fori.job.closed` (a deviation from `docs/product.md`, where they are
  listed as optional).
- **Fori's first working day.** On `fori.candidate.hired`, Moaref reads
  `GET {MOAREF_FORI_API_URL}/v1/hires?from=<hire day>` and takes the start date of the matching
  application. The call carries `X-Resana-Org` and a token Core issues for `audience=fori`,
  `scope=fori.hires:read`; the token is cached until a minute before it expires. Without the URL,
  or when Fori does not list the hire, the day of the hire counts.
- **Switching partners off.** `MOAREF_CONNECT_<PARTNER>=false` unsubscribes from that partner's
  topics and ignores its events.

## Consequences

- An erased person or a closed organisation cannot come back through an earlier token, a replay, a
  late event or a scheduled job.
- Fori lists a hire to a service caller only when the applicant granted the hand-over. Without the
  grant, Moaref uses the day of the hire, and HR can move the date.
- The partners publish their schemas differently. Fori and Pazira nest `$defs` inside `data` while
  their `$ref`s point at the document root, so a whole CloudEvent does not validate against them.
  Kadr publishes the `data` schema alone. Moaref validates the `data` part. Its own published
  schemas keep `$defs` at the root, so the whole CloudEvent validates.
- Kadr's `kadr.candidate.hired` has no `resana_application_id`. Moaref finds the referral through
  the Kadr id it learned from an earlier `kadr.application.stage_changed`.
