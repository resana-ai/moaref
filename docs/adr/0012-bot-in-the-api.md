# 12. Bot conversations run in the API, not in moaref-share

- Status: superseded by [0016](0016-bots-through-core-connections.md) (updates and replies go through
  the organisation's own bot connection in Core; the conversation still runs in the API)
- Date: 2026-10-22

## Context

The doc puts the Bale and Telegram bot in `moaref-share`. Every bot command (jobs, quick referral,
my link, my referrals, rewards) reads or writes API data with the member's permissions.

## Decision

Core `comms` delivers inbound messages to `POST /v1/hooks/comms` on the API (service token);
replies go back through `POST /platform/v1/messages`. A chat is bound to a member with a
single-use `/start <token>` minted in the portal. A quick referral is a short conversation kept in
Valkey for 30 minutes and then forgotten; it ends in the same `intake` code as the portal, with the
same daily cap, suppression check and idempotency.

## Consequences

`moaref-share` stays a stateless read path (redirects, cards, QR) that scales on requests alone, and
the bot cannot drift from the portal's rules. The API carries the bot's small load; its HPA already
covers it.
