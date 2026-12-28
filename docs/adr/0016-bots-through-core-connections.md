# 16. Bots are the organisation's own, connected through Resana Core

- Status: accepted
- Date: 2026-12-09
- Supersedes: [0012](0012-bot-in-the-api.md) for how updates arrive and replies leave; the
  conversation itself still runs in the API

## Context

ADR 0012 had Core `comms` deliver inbound bot messages to `POST /v1/hooks/comms` with Core's service
token, and replies went back through `POST /platform/v1/messages` to bots Moaref named in its own
settings (`MOAREF_BALE_BOT`, `MOAREF_TELEGRAM_BOT`). Core never delivered those messages, and a
shared Moaref bot would have answered every organisation from one name.

Resana Core now connects messenger bots per organisation (`POST /platform/v1/connections`,
`kind: messenger_bot`). Core keeps the bot token, sets the provider webhook, and forwards each
update to the hook the product declares in its manifest (`messenger.hook_url`). Each delivery is
signed with a short-lived JWT (`typ: resana-hook+jwt`, `aud: moaref`, `body_sha256`). Replies and
keyboards go through `POST /platform/v1/connectors/{id}/replies`, button presses are answered
through `/connectors/{id}/callback-answers`, and `POST /platform/v1/messenger/hook/ping` makes
Core's worker post a signed ping to the hook.

## Decision

- An owner or admin connects the organisation's Bale or Telegram bot in **Settings → Bots**. The web
  app calls Moaref with the person's token and Moaref calls `POST /connections` with that same
  token, so Core checks the person's role and the bot token itself. Moaref keeps only the
  connection id, provider, bot name and who connected it (`bot_connections`), never the bot token.
  A revoked or wrong token is Core's 422, shown as `bot_token_invalid`.
- `POST /v1/hooks/messenger` accepts only Core's hook JWT. It checks the signature against Core's
  JWKS, `aud`, `iss`, `exp`, `sub: resana-core`, `purpose: messenger.update`, and that the body's
  SHA-256 and its `type`, `org_id`, `connection_id` and `update_id` match the claims. A hook token
  is refused everywhere else as an access token (by its `typ` before the JWKS lookup and by its
  claims after).
- Each update is handled once: `(connection_id, update_id)` is inserted before the conversation runs
  and removed again if handling fails, so Core's retry is handled. Rows older than eight days are
  forgotten nightly.
- The reply to an update goes back through that update's connection with
  `Idempotency-Key: moaref-reply:{connection_id}:{update_id}`. Moaref has no other way to write to a
  chat. Its own bot receiver, bot-token settings and the `bot_reply` message template are gone.
- Deep links (`/start <token>`) name the organisation's connected bot; with no live bot the portal
  hides the channel and the API answers 409 `bot_not_connected`. Disconnecting a bot unlinks every
  member chat that came through it.
- The manifest gives the web client `core.connections:write` and `moaref-api` `core.connectors:use`
  and `core.messages:read`.
- Every fan-out (campaign announcements, reward notices, HR alerts, job-closed notices) sends one
  request per recipient with its own key, `{base}:{recipient}:{channels}`, where a recipient without
  a user id is a hash of its contacts. One shared key made Core replay the first answer to everyone.

## Consequences

- Each organisation's employees talk to a bot with the organisation's own name, and a leaked Moaref
  credential cannot write to any chat.
- Member notices (campaign started, reward approved, …) first went out as in-app, email and push
  only, because `POST /notifications` could not name a connection (Core gap 8).
- Update (Core 654488c): a member who linked a chat now gets the notice through the organisation's
  bot. The request names the bot's `connection_id` and sets `failover: true`, so Core tries the
  bot first and then email. Core refuses the whole request when the connection is gone or the chat
  never reached the bot (404, 422 or 403). Moaref then sends the notice again without the bot.
  `test_a_notice_names_the_organisations_bot` is a normal test now.
- The black-box test asks real Core to ping a real Moaref app over HTTP and checks the delivery
  status. A real bot answering a real chat needs a real bot token and cannot run here; the
  conversation is tested by inserting the connection row and driving `bot.handle` directly.
