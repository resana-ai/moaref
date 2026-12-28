# 20. What needs the old Core stays behind a setting that is off; the stack runs on Core v2

- Status: accepted
- Date: 2026-12-17

## Context

Two lines of work met in this repository. One built Moaref against the first Resana Core
(`kadr_platform`, the "old Core": Keycloak sign-in, a `PUT` of the product's manifest at start-up,
an integrations hub and a browser-companion service). The other moved Moaref onto Resana Core v2
(`resana_core`, vendored at `platform/core`): the product's own manifest `deploy/resana/product.yaml`,
delegated tokens, Core's policy gate and approvals for agents, tombstones, partner event contracts
and tests that run on the real Core ([ADR 0016](0016-bots-through-core-connections.md),
[0017](0017-tombstones-and-partner-events.md), [0018](0018-mcp-through-cores-gateway.md)).
Core v2 is the live Core. Some features of the first line asked Core for something v2 does not have.

## Decision

- **Core integration follows Core v2.** Registration is the manifest file (all 22 MCP tools with their
  class and scope are in it); the start-up `PUT` (`core_registration.py`, `MOAREF_CORE_REGISTER`) and
  the in-process Core stand-in (`platform/fake.py`, [ADR 0006](0006-in-process-core-stand-in.md))
  are gone. Tests run on the vendored Core.
- **The seventeen MCP tools of the first line are kept** and run on the v2 framework (ADR 0018,
  addendum): classes, Core's policy gate, approvals, delegated tokens, audit.
- **Browser companion** (a service of the old Core that pairs a browser with the company; the page
  _Settings → Browser companion_ and its proxy `/api/companion/*`; `refer_candidate`'s input for a
  person found on a web page and its answer `link_to_send`): code kept, **off by default**.
  `MOAREF_COMPANION_TOOLS` turns on the tool input; `MOAREF_COMPANION` (web, read at request time) shows the page and
  the proxy. Core v2 has no companion endpoints.
- **Sharing a job** (`share_job`): the company's Telegram or Bale channel uses v2's
  `POST /connectors/{provider}/post`, which needs a channel connection a person makes at Core. A
  member's own LinkedIn account needs the old Core's integrations hub; v2 answers `no_connection`, so
  the tool answers `service-not-connected`. Nothing is faked.
- **Members join on first use** (`MOAREF_ORG_MEMBERS_JOIN`): kept, off by default, uses v2's
  authorisation and user endpoints.
- **The ecosystem bundle** (`ecosystem/`, 0.5.0: Keycloak, the first Core, LiteLLM, Copilot demo)
  describes the first stack, not Core v2. It is kept for reference and is not the way to run
  Moaref; the README and `compose.yaml` describe the live way. It is not updated by this repository.
- **What Core v2 lacks** is in `docs/integration-requests.md`.

## Consequences

- A fresh checkout starts and passes its tests without the old Core or the companion.
- The brand colour read from Core's public appearance endpoint, the Copilot command menu and the
  Export Center links need the old Core's endpoints and degrade to nothing without them.
- Turning a feature on is a setting, never a code change; none of them imports something that no
  longer exists.
