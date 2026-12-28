# 18. Agents reach Moaref's MCP tools through Core; a person approves what leaves their hands

- Status: accepted
- Date: 2026-12-09

## Context

Moaref serves twenty-two MCP tools at `/mcp` (five at the start, seventeen added later; see the addendum) (`/api/mcp` behind the gateway). Resana Core publishes them
to agents as `moaref.<tool>` through its own `/mcp` gateway and decides how freely an agent acts for
a person. Each person sets an autonomy profile per agent at Core: `observe`, `suggest`,
`act_with_approval` or `autonomous_within_limits` with daily caps. Two kinds of caller reach the
tools:

- **Through the gateway.** Core checks its policy (without spending a grant) and, when the person
  must decide, raises an approval of its own. Once the person approves, the same call is relayed to
  Moaref with a delegated token: `aud: moaref`, `act: {sub: resana-core, agent, run}` and the
  person's `org_id`. Core grants that agent one use of that action for that subject, and writes the
  agent's ledger entry itself.
- **Directly.** An agent client exchanges its own token for Moaref (`agent_id` set, `act.agent`
  empty) and calls `/mcp` itself.

The product spec (§6) wants the referral card to show the candidate's masked mobile, the employee to
change only the endorsement and the note on the relationship, and every call to be audited with
the caller.

## Decision

- **Classes.** Each tool has a class in the manifest (`tools:`), a line `Authority class: …` in its
  description, and MCP annotations that say the same thing:
  - `readOnlyHint` only for `read`;
  - `destructiveHint` only for `critical`;
  - `openWorldHint` for `outward` and `critical`.

  Every tool declares input and output JSON schemas. `critical` actions (approving rewards, payroll,
  duplicate decisions) have no tool; the gate answers `requires_human` if one is ever added.

- **The gate.** A person acting themselves and every `read` pass. For an agent's `write` or
  `outward` call Moaref asks `POST /platform/v1/policies/check`:
  - `deny` → the tool error `forbidden`;
  - `allow` without an approval → the call runs and Moaref adds it to Core's ledger
    (`POST /agents/ledger`), so the daily caps bind;
  - `allow` with an approval id → the call is the one the person approved (below);
  - `pending_approval` → Moaref raises its own approval (`POST /approvals`, kind `tool_call`) and the
    tool answers `{"status": "pending_approval", "approval_id"}` without acting.
- **Moaref's own approval card.** The payload shows the candidate's initials (`س. م.`), the masked
  mobile (`0912***0101`), the job and the relationship. It marks `endorsement` and
  `relationship_note` as the only editable fields. A title and a summary in Persian and English go
  with it, with the same initials and masked mobile. Core shows every approval in an organisation
  to its owners and admins and tells them in the bell and by email. So the card never names the
  candidate, because HR must not learn who was referred before the candidate confirms. The payload carries an HMAC-SHA256
  fingerprint of the organisation, person, agent, action and fixed arguments, keyed with
  `MOAREF_SECRET_KEY`. Its `Idempotency-Key` is a hash of the whole payload, so the same call asked
  twice is one approval and a changed call is a new one. A declined request or one sent back for
  changes is the tool error `approval-declined`.
- **After approval.** The repeated call passes the policy check with the approval id. Moaref reads
  the approval (`GET /approvals/{id}`) and checks its status and the fingerprint. Only then does it
  apply the person's edits to the editable fields, act, and report
  `PUT /approvals/{id}/outcome` (`executed` or `failed`); Core writes that ledger entry. A call that
  is not the approved one is reported `failed` with reason `mismatch` and answers
  `approval-mismatch`.
- **Gateway calls.** The gateway's approval belongs to product `core`, so Moaref cannot read it
  (404). A call whose token says `act.sub: resana-core` with `act.agent` set is trusted as the call
  Core's gateway approved. Moaref does not add a ledger entry for it, because the gateway already
  did.
- **Tokens.** A token with `act` or `agent_id` is an agent. Its run id (`act.run`) and agent are kept
  on the principal. A token bound to an organisation (`org_id`) is refused with `org-mismatch` for
  any other `X-Resana-Org`, and names the organisation when the header is missing.
- **Discovery.** `/mcp` answers a request without a valid token with 401 and
  `WWW-Authenticate: Bearer resource_metadata="…"` (with `error="invalid_token"` for a bad one).
  The RFC 9728 document names Core as the authorization server, the scopes and the resource:
  `MOAREF_MCP_URL`, or the request's own `/mcp`. The document sits between the API's base and
  `/mcp`. With the API at the host's root this is the RFC 9728 §3.1 location. Behind Helm's `/api`
  prefix it is `/api/.well-known/oauth-protected-resource/mcp`, because only paths under `/api`
  reach the API. MCP clients look at the challenge before they build the well-known URL.
- **Audit.** Every call, refused ones included, writes an audit event `mcp.<tool>`. It records the
  caller, the agent, the class, the outcome (`ok`, `pending_approval` or the error slug), `via`
  (`core` or `direct`), the run id, and the referral, approval or link it touched. A referral an agent
  made also carries the agent and the run on `referral.direct`.

## Consequences

- An agent cannot turn an approval into another call: the person's decision covers the fixed
  arguments they saw, and only their own edits change the rest.
- Through Core's gateway the card is Core's. It shows the raw arguments, including the candidate's
  name and full mobile, to the person and to the organisation's owners and admins. It lets the person
  edit every field. Moaref cannot shape it or read it (Core gap, reported). Agents that call Moaref
  directly get Moaref's card.
- On Moaref's card, owners and admins still see the endorsement and the note the employee wrote,
  which may name the candidate. Core has no approval that only the person on whose behalf an agent
  acts may see and decide (Core gap, reported).
- The exact SMS the candidate will get is not in the card: Core renders the template at send time.
- `moaref-api` needs `core.agents:write` for the ledger.
- The integration tests run the real Core: its gateway lists `moaref.*` with their classes, relays a
  referral after a person approves it with a delegated token, and keeps one ledger entry for it.

## Addendum: the other seventeen tools

They go through the same framework (`CATALOG`, the manifest's `tools:`, annotations, the gate, the
audit trail), with the class their effect gives them:

- `read`: `get_my_rewards`, `get_leaderboard`, `get_referral_timeline`, `list_my_share_links`,
  `list_campaigns`, `list_programs`, `get_referral_report`, `list_rewards`, `list_appeals`,
  `get_sync_health`, `get_reward_forecast`. Same scopes and roles as the REST endpoint each
  mirrors; HR tools never return a candidate's name or contacts.
- `write`: `cancel_my_referral` (an employee), `add_referral_note`, `assign_reviewer`
  (recruiters and above), `create_campaign` (HR). An agent that only suggests gets
  `pending_approval`; the note's body and the campaign's announcement are the editable parts.
- `outward`: `announce_campaign` (tells the members; the card says how many would hear) and
  `share_job` (a post on the person's LinkedIn, or the company's Telegram or Bale channel). Both
  are held for approval unless the person let the agent act within limits.

Reward approval, payroll export and duplicate decisions still have no tool.
