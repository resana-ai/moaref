# Moaref · Interfaces

[Introduction](index.md) · [Features](features.md) · [AI agents](agents.md) · **Interfaces** · [Deployment](deployment.md) · [فارسی](../fa/interfaces.md)

Kadr supplies hiring progress for linked roles. In Core, compare referrals with direct applications and Ahanroba pools while retaining each source's own totals.

<p align="center"><img src="../figures/connections.svg" alt="Service handoff and event delivery" width="496"></p>

Use the service base URL and audience-bound token for the target environment. Substitute identifiers from an authorized record. Inspect parameters, request fields and response types in the interactive reference before sending a request.

[Interactive reference](../../../apps/web/public/reference/index.html) · [Connections](../../explore.html?lang=en#connections) · [Filter tools](../../explore.html?lang=en#tools)

## Declared scopes

A dash means the public entry does not assert that flag. Verify effective permissions for the current session.

| Scope | Purpose | Assistant | Staff only |
| --- | --- | --- | --- |
| `moaref.programs:read` | See referral programmes | — | — |
| `moaref.programs:write` | Manage referral programmes | — | — |
| `moaref.jobs:read` | See referable jobs | — | — |
| `moaref.jobs:write` | Manage referable jobs | — | — |
| `moaref.campaigns:read` | See referral campaigns | — | — |
| `moaref.campaigns:write` | Run referral campaigns | — | — |
| `moaref.members:read` | See members | — | — |
| `moaref.members:write` | Manage members | — | — |
| `moaref.referrals:read` | See referrals | — | — |
| `moaref.referrals:write` | Review and move referrals | — | — |
| `moaref.me:read` | See your referrals and rewards | — | — |
| `moaref.me:write` | Refer people and share jobs | — | — |
| `moaref.rewards:read` | See rewards | — | — |
| `moaref.rewards:write` | Decide rewards | — | — |
| `moaref.payroll:read` | See payroll batches | — | — |
| `moaref.payroll:write` | Export payroll batches | — | — |
| `moaref.ats:read` | See sync destinations | — | — |
| `moaref.ats:write` | Manage sync destinations | — | — |
| `moaref.settings:read` | See settings | — | — |
| `moaref.settings:write` | Change settings | — | — |
| `moaref.reports:read` | See reports | — | — |
| `moaref.ops:read` | See organisations' referral health (Resana operations) | — | Yes |
| `moaref.ops:write` | Block abusive links and purge referrals (Resana operations) | — | Yes |

## MCP tools

<p align="center"><img src="../figures/tools.svg" alt="Workflow, tools and verification" width="496"></p>

Each row names a tool and its declared class. Read the tool policy and approval steps before a change.

| Tool | Class | Activation indicated in the reference |
| --- | --- | --- |
| `moaref.announce_campaign` | `outward` | No |
| `moaref.change_jobs_status` | `outward` | No |
| `moaref.change_referral_status` | `outward` | No |
| `moaref.end_campaign` | `outward` | No |
| `moaref.refer_candidate` | `outward` | No |
| `moaref.resend_referral` | `outward` | No |
| `moaref.share_job` | `outward` | No |
| `moaref.draft_campaign_announcement` | `read` | No |
| `moaref.draft_share_texts` | `read` | No |
| `moaref.get_campaign` | `read` | No |
| `moaref.get_campaign_stats` | `read` | No |
| `moaref.get_fairness_report` | `read` | No |
| `moaref.get_job` | `read` | No |
| `moaref.get_job_stats` | `read` | No |
| `moaref.get_leaderboard` | `read` | No |
| `moaref.get_member` | `read` | No |
| `moaref.get_my_preferences` | `read` | No |
| `moaref.get_my_referrals` | `read` | No |
| `moaref.get_my_rewards` | `read` | No |
| `moaref.get_program` | `read` | No |
| `moaref.get_program_terms` | `read` | No |
| `moaref.get_referral` | `read` | No |
| `moaref.get_referral_report` | `read` | No |
| `moaref.get_referral_timeline` | `read` | No |
| `moaref.get_reward` | `read` | No |
| `moaref.get_reward_forecast` | `read` | No |
| `moaref.get_sync_health` | `read` | No |
| `moaref.list_appeals` | `read` | No |
| `moaref.list_campaigns` | `read` | No |
| `moaref.list_job_suggestions` | `read` | No |
| `moaref.list_jobs` | `read` | No |
| `moaref.list_members` | `read` | No |
| `moaref.list_monthly_hires` | `read` | No |
| `moaref.list_my_share_links` | `read` | No |
| `moaref.list_payroll_batches` | `read` | No |
| `moaref.list_programs` | `read` | No |
| `moaref.list_referable_jobs` | `read` | No |
| `moaref.list_referral_notes` | `read` | No |
| `moaref.list_referrals` | `read` | No |
| `moaref.list_review_queue` | `read` | No |
| `moaref.list_reward_rules` | `read` | No |
| `moaref.list_rewards` | `read` | No |
| `moaref.open_person_step` | `read` | No |
| `moaref.preview_reward` | `read` | No |
| `moaref.search_records` | `read` | No |
| `moaref.add_referral_note` | `write` | No |
| `moaref.add_suggested_jobs` | `write` | No |
| `moaref.assign_reviewer` | `write` | No |
| `moaref.cancel_my_referral` | `write` | No |
| `moaref.create_campaign` | `write` | No |
| `moaref.create_job` | `write` | No |
| `moaref.get_share_link` | `write` | No |
| `moaref.set_monthly_hires` | `write` | No |
| `moaref.set_my_preferences` | `write` | No |
| `moaref.set_my_relationship` | `write` | No |
| `moaref.undo_referral_status` | `write` | No |
| `moaref.update_campaign` | `write` | No |
| `moaref.update_job` | `write` | No |

## Events

| Direction | Published contract names |
| --- | --- |
| Publishes | `moaref.referral.submitted`, `moaref.referral.status_changed`, `moaref.reward.approved`, `moaref.reward.paid`, `moaref.payroll_batch.exported` |
| Consumes | `core.*`, `kadr.application.stage_changed`, `kadr.candidate.hired`, `kadr.job.published`, `kadr.job.closed`, `fori.application.received`, `fori.application.status_changed`, `fori.candidate.hired`, `pazira.probation.ended`, `pazira.new_hire.withdrawn` |
| Webhooks | — |

Match the event identifier to the receiving record before replaying a delivery. Confirm the connection separately for this installation.

## HTTP operations

| Method | Path | Operation |
| --- | --- | --- |
| `GET` | `/v1/activity` | Decisions, exports and settings changes |
| `GET` | `/v1/appeals` | Referrers' appeals |
| `POST` | `/v1/appeals/{appeal_id}/decide` | Uphold or dismiss, with a reason |
| `GET` | `/v1/ats-connections` | Destinations and their health |
| `POST` | `/v1/ats-connections` | Add a destination (webhook signing secret shown once) |
| `DELETE` | `/v1/ats-connections/{connection_id}` | Delete; pending deliveries are cancelled or moved |
| `GET` | `/v1/ats-connections/{connection_id}` | A destination |
| `PATCH` | `/v1/ats-connections/{connection_id}` | Edit a destination or its status mapping (If-Match) |
| `GET` | `/v1/ats-connections/{connection_id}/deliveries` | Delivery log without personal data |
| `POST` | `/v1/ats-connections/{connection_id}/deliveries/{delivery_id}/retry` | Send one delivery again |
| `GET` | `/v1/ats-connections/{connection_id}/files` | Periodic CSV files (15-minute links) |
| `POST` | `/v1/ats-connections/{connection_id}/rotate-secret` | New signing secret (shown once) |
| `POST` | `/v1/ats-connections/{connection_id}/status-import` | Import statuses from CSV (referral_id or external_ref, stage, date) |
| `GET` | `/v1/ats-connections/{connection_id}/status-import/{import_id}` | Result of a status import |
| `POST` | `/v1/ats-connections/{connection_id}/test` | Send a sample with made-up data |
| `GET` | `/v1/campaigns` | Campaigns (members see the active ones) |
| `POST` | `/v1/campaigns` | Create a campaign (multiplier or bonus; overlapping campaigns never stack) |
| `DELETE` | `/v1/campaigns/{campaign_id}` | Delete a scheduled campaign |
| `GET` | `/v1/campaigns/{campaign_id}` | A campaign |
| `PATCH` | `/v1/campaigns/{campaign_id}` | Edit a campaign (If-Match) |
| `POST` | `/v1/campaigns/{campaign_id}/announce` | Without confirm: how many members would hear; with confirm: send |
| `POST` | `/v1/campaigns/{campaign_id}/announcement-draft` | Draft the announcement from the campaign's facts; HR edits it and saves it |
| `POST` | `/v1/campaigns/{campaign_id}/end` | End early, with a reason |
| `GET` | `/v1/campaigns/{campaign_id}/stats` | Effect against the 8 weeks before |
| `POST` | `/v1/exports` | Export asynchronously; candidate contacts only with a reason |
| `GET` | `/v1/exports/{export_id}` | Status and a 15-minute link (only for its creator) |
| `GET` | `/v1/hiring-stats` | Monthly hiring numbers entered by HR |
| `PUT` | `/v1/hiring-stats/{period}` | Total hires of a Jalali month (organisations without a connected ATS) |
| `POST` | `/v1/hooks/messenger` | Bot updates (and pings) from Resana Core, signed with a resana-hook+jwt |
| `GET` | `/v1/invite-links` | Join links limited to company email domains |
| `POST` | `/v1/invite-links` | Create a join link (URL shown once) |
| `DELETE` | `/v1/invite-links/{link_id}` | Revoke a join link |
| `GET` | `/v1/jobs` | Referable jobs |
| `POST` | `/v1/jobs` | Create a job |
| `POST` | `/v1/jobs/bulk` | Close, pause, open or re-rule many jobs |
| `POST` | `/v1/jobs/import` | Import from CSV (dry run first) or accept Kadr/Core/Fori suggestions |
| `GET` | `/v1/jobs/import/{import_id}` | Import status and error file |
| `GET` | `/v1/jobs/suggestions` | Open Kadr, Core or Fori jobs not yet referable |
| `DELETE` | `/v1/jobs/{job_id}` | Delete a draft job |
| `GET` | `/v1/jobs/{job_id}` | A job with its reward and counts |
| `PATCH` | `/v1/jobs/{job_id}` | Edit, close or re-open a job (If-Match) |
| `GET` | `/v1/jobs/{job_id}/preview` | The referral page and card as candidates see them |
| `GET` | `/v1/jobs/{job_id}/stats` | Clicks, form starts, referrals and stages — no names |
| `GET` | `/v1/leaderboard` | Leaderboard of members who opted in |
| `GET` | `/v1/me` | The caller: organisations, HR roles, membership, terms and bots |
| `POST` | `/v1/me/appeals` | Appeal a credit or reward decision |
| `POST` | `/v1/me/channel-links` | Deep link that connects Bale or Telegram |
| `DELETE` | `/v1/me/channel-links/{channel}` | Disconnect a bot |
| `GET` | `/v1/me/jobs` | Referable jobs with today's reward, campaign and my link |
| `GET` | `/v1/me/preferences` | My preferences |
| `PUT` | `/v1/me/preferences` | Name on links, leaderboard, channels and language |
| `GET` | `/v1/me/referrals` | My referrals as a coarse status |
| `POST` | `/v1/me/referrals` | Refer someone directly: one SMS; HR sees nothing until they confirm |
| `GET` | `/v1/me/referrals/{referral_id}` | Timeline of a referral and its reward |
| `POST` | `/v1/me/referrals/{referral_id}/cancel` | Cancel a direct referral before the candidate confirms; their data is erased at once |
| `POST` | `/v1/me/referrals/{referral_id}/relationship` | Declare the relationship (link referrals) |
| `GET` | `/v1/me/rewards` | My rewards and points |
| `GET` | `/v1/me/share-links` | My links |
| `POST` | `/v1/me/share-links` | My link for a job (asking again returns the same link) |
| `DELETE` | `/v1/me/share-links/{link_id}` | Revoke my link |
| `GET` | `/v1/me/share-links/{link_id}` | A link with aggregate numbers (never who opened it) |
| `GET` | `/v1/me/share-links/{link_id}/card` | Square and story cards, QR and ready text |
| `POST` | `/v1/me/share-links/{link_id}/drafts` | Share messages for my link: AI drafts checked against the job, or ready-made texts |
| `POST` | `/v1/me/terms/accept` | Accept the current terms of a program |
| `GET` | `/v1/members` | Members with their numbers |
| `POST` | `/v1/members` | Invite one member (SMS or email) |
| `POST` | `/v1/members/bulk` | Resend invites, move department or deactivate many members |
| `POST` | `/v1/members/import` | Invite from CSV (up to 5,000 rows; dry run first) |
| `GET` | `/v1/members/import/{import_id}` | Import status and error file |
| `POST` | `/v1/members/join` | Join with an invitation token or a domain link, after Sign in with Resana |
| `GET` | `/v1/members/{member_id}` | A member |
| `PATCH` | `/v1/members/{member_id}` | Change department or code, or mark as left (If-Match) |
| `POST` | `/v1/members/{member_id}/points-adjustments` | Adjust points by hand, with a reason (append-only ledger) |
| `POST` | `/v1/members/{member_id}/reinstate` | Lift a suspension |
| `POST` | `/v1/members/{member_id}/resend-invite` | Send the invitation again (at most 3 times) |
| `POST` | `/v1/members/{member_id}/suspend` | Suspend with a reason |
| `GET` | `/v1/ops/dsr/{dsr_id}` | How a DSR was processed here |
| `POST` | `/v1/ops/referrals/{referral_id}/purge` | Immediate erasure by legal order (two people) |
| `POST` | `/v1/ops/share-links/{code}/block` | Block an abused link, with a reason |
| `GET` | `/v1/ops/tenants/{tenant_id}/health` | Queues, deliveries and connections — no PII |
| `GET` | `/v1/payroll-batches` | Payroll batches |
| `POST` | `/v1/payroll-batches` | Draft the month's batch from approved rewards with no hold |
| `GET` | `/v1/payroll-batches/{batch_id}` | A batch with its lines |
| `PATCH` | `/v1/payroll-batches/{batch_id}` | Add or remove rewards of a draft (If-Match) |
| `POST` | `/v1/payroll-batches/{batch_id}/export` | Render the file with a checksum (the same batch always gives the same file) |
| `GET` | `/v1/payroll-batches/{batch_id}/file` | 15-minute link to the file |
| `POST` | `/v1/payroll-batches/{batch_id}/mark-paid` | Payroll ran: mark paid, with per-reward exceptions |
| `POST` | `/v1/payroll-batches/{batch_id}/reopen` | Reopen before payment: a new draft version takes over |
| `GET` | `/v1/payroll-mappings` | Column mappings of the payroll file |
| `POST` | `/v1/payroll-mappings` | Add a mapping |
| `DELETE` | `/v1/payroll-mappings/{mapping_id}` | Delete an unused mapping |
| `PATCH` | `/v1/payroll-mappings/{mapping_id}` | Edit a mapping (If-Match) |
| `POST` | `/v1/payroll-mappings/{mapping_id}/preview` | A sample file with 3 made-up rows |
| `GET` | `/v1/programs` | Programs |
| `POST` | `/v1/programs` | Create a program (draft) with an optional default reward rule |
| `GET` | `/v1/programs/{program_id}` | A program with its rules and terms version |
| `PATCH` | `/v1/programs/{program_id}` | Edit a program (If-Match) |
| `GET` | `/v1/programs/{program_id}/acceptances` | Who accepted which version |
| `POST` | `/v1/programs/{program_id}/activate` | Activate (needs published terms) |
| `POST` | `/v1/programs/{program_id}/archive` | Archive (no open jobs) |
| `POST` | `/v1/programs/{program_id}/duplicate` | Copy a program with its rules and terms, e.g. for a new year |
| `POST` | `/v1/programs/{program_id}/pause` | Pause: links show a paused page |
| `POST` | `/v1/programs/{program_id}/reward-preview` | What a referral of a job made at a date earns |
| `GET` | `/v1/programs/{program_id}/reward-rules` | Reward rules of a program |
| `POST` | `/v1/programs/{program_id}/reward-rules` | Add a rule: default, department or job |
| `GET` | `/v1/programs/{program_id}/terms` | Published versions of the terms |
| `POST` | `/v1/programs/{program_id}/terms` | Publish a new version (immutable); members may have to accept it again |
| `GET` | `/v1/programs/{program_id}/terms/{version}` | One version of the terms |
| `GET` | `/v1/programs/{program_id}/terms/{version}/diff` | Changes against another version |
| `GET` | `/v1/public/apply/{code}` | The referral page: job summary, who referred you (if allowed), consent |
| `POST` | `/v1/public/apply/{code}` | Apply with consent (after Sign in with Resana) |
| `POST` | `/v1/public/apply/{code}/resume` | Upload URL for a résumé (kept 24 h unless you confirm); pre-fill |
| `GET` | `/v1/public/invitations/{token}` | A direct referral invitation |
| `POST` | `/v1/public/invitations/{token}/confirm` | Confirm with consent |
| `POST` | `/v1/public/invitations/{token}/decline` | «No, thanks»: your data is erased and this company won't message you for 12 months |
| `POST` | `/v1/public/invitations/{token}/report` | «I didn't want this message» |
| `POST` | `/v1/public/invitations/{token}/resume` | Upload URL for a résumé before confirming an invitation (kept 24 h); pre-fill |
| `GET` | `/v1/public/referrals/{token}` | Your status page: what was shared, with whom, and the status |
| `POST` | `/v1/public/referrals/{token}/data-request` | Export or erase your data (SMS code) |
| `POST` | `/v1/public/referrals/{token}/otp` | Send an SMS code before an action on the status page |
| `PATCH` | `/v1/public/referrals/{token}/preferences` | Whether the referrer sees the coarse status (SMS code) |
| `POST` | `/v1/public/referrals/{token}/withdraw` | Withdraw (SMS code); the destination is told |
| `GET` | `/v1/referrals` | Confirmed referrals with filters |
| `POST` | `/v1/referrals/bulk` | Status, resend or assignment for up to 100 referrals |
| `GET` | `/v1/referrals/{referral_id}` | Details: résumé, relationship, conflicts, history |
| `POST` | `/v1/referrals/{referral_id}/assign` | Set the reviewer |
| `POST` | `/v1/referrals/{referral_id}/conflict-review` | Confirm or dismiss conflict flags |
| `POST` | `/v1/referrals/{referral_id}/duplicate-decision` | Decide a duplicate or override credit — a person, with a reason of 20+ characters |
| `GET` | `/v1/referrals/{referral_id}/notes` | Internal HR notes |
| `POST` | `/v1/referrals/{referral_id}/notes` | Add a note (encrypted) |
| `POST` | `/v1/referrals/{referral_id}/panel-exclusion` | Record how the referrer is kept off the evaluation panel |
| `POST` | `/v1/referrals/{referral_id}/relationship-review` | Close a relationship the candidate flagged as wrong |
| `POST` | `/v1/referrals/{referral_id}/resend` | Deliver to the destination again |
| `GET` | `/v1/referrals/{referral_id}/resume-url` | 60-second link to the résumé; every view is audited |
| `POST` | `/v1/referrals/{referral_id}/status` | Change the status by hand (destinations none/email/csv, or a silent ATS) |
| `POST` | `/v1/referrals/{referral_id}/status/undo` | Undo the last manual change (10 minutes, before the referrer is told) |
| `GET` | `/v1/reports/campaigns` | Campaigns against their baseline |
| `GET` | `/v1/reports/channels` | Share channels: clicks, referrals, hires |
| `GET` | `/v1/reports/fairness` | Team shares, kinship share and concentration — aggregates only |
| `GET` | `/v1/reports/funnel` | Clicks → form starts → referrals → confirmed → stages |
| `GET` | `/v1/reports/members` | Participation by department (groups under 10 hidden) |
| `GET` | `/v1/reports/overview` | Referrals, hires, participation, share of hires and cost |
| `GET` | `/v1/reports/rewards` | Rewards by status and cost per hire |
| `GET` | `/v1/review-queue` | Possible duplicates, conflict flags and flagged relationships |
| `DELETE` | `/v1/reward-rules/{rule_id}` | Delete a rule no reward used |
| `PATCH` | `/v1/reward-rules/{rule_id}` | Edit a rule; only future rewards change (If-Match) |
| `GET` | `/v1/rewards` | Rewards with filters |
| `POST` | `/v1/rewards/bulk-approve` | Approve up to 50 rewards, with segregation of duties checked for each |
| `POST` | `/v1/rewards/bulk-confirm-employment` | Confirm employment for many due rewards (each checked on its own) |
| `GET` | `/v1/rewards/forecast` | What was paid, what is owed now and what comes due, by Jalali month |
| `GET` | `/v1/rewards/{reward_id}` | Calculation and history |
| `PATCH` | `/v1/rewards/{reward_id}` | Amend amount or due date before approval, with a reason (If-Match) |
| `POST` | `/v1/rewards/{reward_id}/approve` | Approve — an approver who is neither the referrer nor the employment confirmer |
| `POST` | `/v1/rewards/{reward_id}/confirm-employment` | Both people still work here on the due date |
| `POST` | `/v1/rewards/{reward_id}/hold` | Hold with a reason |
| `POST` | `/v1/rewards/{reward_id}/reject` | Reject with a reason (appealable) |
| `POST` | `/v1/rewards/{reward_id}/release` | Release a hold |
| `POST` | `/v1/rewards/{reward_id}/void` | Void with a reason |
| `GET` | `/v1/saved-views` | My saved views |
| `POST` | `/v1/saved-views` | Save a view |
| `DELETE` | `/v1/saved-views/{view_id}` | Delete a view |
| `GET` | `/v1/settings` | Organisation settings |
| `PATCH` | `/v1/settings` | Change settings (If-Match) |
| `GET` | `/v1/settings/bots` | The organisation's connected bots |
| `POST` | `/v1/settings/bots` | Connect the organisation's Bale or Telegram bot at Resana Core |
| `POST` | `/v1/settings/bots/ping` | Ask Core for a test delivery to Moaref's bot hook, and how it went |
| `DELETE` | `/v1/settings/bots/{connection_id}` | Disconnect the bot (members' chats with it are unlinked) |
| `POST` | `/v1/sync/{connection_id}/status` | Inbound status from an ATS, signed with Resana-Signature (HMAC-SHA256, 5 minutes) |
| `POST` | `/v1/uploads` | Upload URL for a CSV file (members, jobs or ATS statuses) |
| `GET` | `/v1/webhooks` | Subscriptions to Moaref's public events |
| `POST` | `/v1/webhooks` | Subscribe (secret shown once) |
| `DELETE` | `/v1/webhooks/{webhook_id}` | Unsubscribe |
| `GET` | `/v1/webhooks/{webhook_id}` | A subscription |
| `PATCH` | `/v1/webhooks/{webhook_id}` | Change events, URL or pause |
| `GET` | `/v1/webhooks/{webhook_id}/deliveries` | Deliveries and retries |
| `POST` | `/v1/webhooks/{webhook_id}/rotate-secret` | New signing secret (shown once) |
| `POST` | `/v1/webhooks/{webhook_id}/test` | Send a test event |

[Introduction](index.md) · [Features](features.md) · [AI agents](agents.md) · **Interfaces** · [Deployment](deployment.md)
