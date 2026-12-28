# Requests to Resana Core v2

What Moaref asks of Core v2 that v2 does not offer yet. Each is kept behind a setting or answers
a clear error until Core has it (ADR 0020).

1. **A member's own LinkedIn.** `POST /connectors/linkedin/share` with `user_id`, `personal: true`,
   `text`, `url`, `title`: publish a post on that member's own LinkedIn account. v2 answers 404
   `no_connection` ("linkedin has no API integration"), so `share_job` with `channel: linkedin`
   answers `service-not-connected`.
2. **Company channel without a conversational bot.** `share_job` for Telegram and Bale posts through
   `POST /connectors/{provider}/post`, which needs a channel connection (not the organisation's bot
   connection, `kind: messenger_bot`). Moaref has no way to ask a person to make one; a link from
   _Settings → Bots_ to Core's connection page would do.
3. **Browser companion.** Pairing, devices and status (`/platform/v1/companion/*`) and the overlay
   that drives `refer_candidate` from a profile page. Moaref's page and tool input exist and are off
   (`MOAREF_COMPANION` in the web app, `MOAREF_COMPANION_TOOLS` in the API).
4. **Company brand colour.** `GET /platform/v1/public/orgs/{org_id}/appearance`: the app reads it
   when the endpoint exists and shows its own colours when not.
