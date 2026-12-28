# What an assistant can do in Moaref

Written by `python scripts/agent_actions.py` from `apps/api/src/moaref_api/mcp`. A test compares it with the API's routes, so a new action needs a tool or a reason.

Classes: `read` looks. `write` changes something inside the company. `outward` reaches another person or changes what they see, and waits for a person's yes in Resana. `critical` is a person's own decision: the tool only returns the page.

Tools: 58.

## Tools

| Tool | Class | What it does |
| --- | --- | --- |
| `add_referral_note` | write | Add an internal HR note to a referral (stored encrypted, never shown to the referrer or the candidate). |
| `add_suggested_jobs` | write | Choose one source and program, with distinct IDs from list_job_suggestions. |
| `announce_campaign` | outward | Tell the members a campaign is on, through the channels the campaign names. |
| `assign_reviewer` | write | Set who reviews a referral: a user id, or nothing to clear it. |
| `cancel_my_referral` | write | Cancel one of the user's own direct referrals before the candidate confirms it. |
| `change_jobs_status` | outward | Open jobs for referral, pause them or close them. |
| `change_referral_status` | outward | Move a referral to in review, interviewing or offer. |
| `create_campaign` | write | Create a referral campaign for some jobs of a program: either a multiplier (1 to 5) or a bonus on top of the normal reward, between two moments. |
| `create_job` | write | Create a draft job in a referral program. |
| `draft_campaign_announcement` | read | Write a draft of the announcement of a campaign. |
| `draft_share_texts` | read | Write a few short texts the user can post with their own link. |
| `end_campaign` | outward | End a campaign now, with a reason. |
| `get_campaign` | read | One campaign: its jobs, dates, multiplier or bonus, announcement text and status. |
| `get_campaign_stats` | read | Links, referrals and hires during a campaign beside the usual week, and the extra reward per hire. |
| `get_fairness_report` | read | How evenly referrals are spread over teams, the share of family referrals and how much comes from a few people. |
| `get_job` | read | One job of a referral program as HR set it up: text, program, reward and status. |
| `get_job_stats` | read | How the referrals of one job go: visits, started forms, confirmed, in review, interviewing, hired, and by channel. |
| `get_leaderboard` | read | The points leaderboard of members who chose to appear on it, for this month, this quarter or all time, with the user's own rank. |
| `get_member` | read | One member of the referral program: team, status, links, referrals, hires and points. |
| `get_my_preferences` | read | The user's own settings: name on links, leaderboard, channels and language. |
| `get_my_referrals` | read | The user's own referrals with their coarse status and reward. |
| `get_my_rewards` | read | The user's own rewards with status, amount and the day each becomes payable, their points and totals by status. |
| `get_program` | read | The rules of one referral program: who may refer, who is excluded, how long a referral counts, and how many jobs and members it has. |
| `get_program_terms` | read | The published versions of a program's terms, with their text and what changed. |
| `get_referral` | read | One referral for the reviewer: job, status, how long it waits, flags and its history. |
| `get_referral_report` | read | One of the referral reports. |
| `get_referral_timeline` | read | One of the user's own referrals step by step: when it was sent, confirmed and moved, its coarse status and its reward, and whether it can still be cancelled or appealed. |
| `get_reward` | read | One reward: amount, status, dates, what holds it and its history. |
| `get_reward_forecast` | read | Reward money in time, by Jalali month, for HR and reward approvers: what was paid in the last months, what probation ending in each coming month makes payable (expected) and how much of it a hold stops (on_hold), and the pipeline owed now (eligible, approved, exported). |
| `get_share_link` | write | The user's personal short link, cards, QR code and a ready Persian text for a job. |
| `get_sync_health` | read | Where confirmed referrals are delivered (Kadr, another ATS, email) and whether each destination is healthy: the last success, the last error and how many deliveries wait. |
| `list_appeals` | read | Appeals referrers raised about a credit or a reward decision, with their status (open, upheld, dismissed). |
| `list_campaigns` | read | Referral campaigns: the jobs they cover, the multiplier or bonus, the dates and the status. |
| `list_job_suggestions` | read | Jobs from Kadr, Fori or Resana awaiting review. |
| `list_jobs` | read | The jobs HR runs referrals for, drafts and closed ones too, with their status and how many links and open referrals each has. |
| `list_members` | read | The people who can refer, by name and team, with their status, links, referrals, hires and points. |
| `list_monthly_hires` | read | The total hires HR entered for each Jalali month; the share of referrals uses them. |
| `list_my_share_links` | read | The user's personal links for the jobs they shared, with the clicks, form starts and referrals each brought. |
| `list_payroll_batches` | read | The monthly payroll batches of rewards with their status, number and total. |
| `list_programs` | read | The company's referral programs: status, who may refer, how long a referrer keeps the credit, whether direct referrals and the leaderboard are on, the terms version and how many jobs are open in each. |
| `list_referable_jobs` | read | Jobs of the user's organisation open for referral, with today's reward and active campaign. |
| `list_referral_notes` | read | The reviewers' notes on one referral, with phone numbers and addresses hidden. |
| `list_referrals` | read | Confirmed referrals for HR (recruiter and above): status, flags and days waiting — never names, contacts, résumés or endorsements. |
| `list_review_queue` | read | Referrals that need a decision: possible duplicates, conflicts of interest and missing relationships, oldest first. |
| `list_reward_rules` | read | The reward rules of a program: amount, probation and points, for the whole company, a team or one job. |
| `list_rewards` | read | Rewards for HR and reward approvers: status (pending_probation, eligible, approved, rejected, exported, paid, void), amount, the job, the day each becomes payable, a hold with its reason (an open appeal, an unreviewed conflict, a missing or flagged relationship) and what needs attention. |
| `open_person_step` | read | Get the page where a person does what no assistant may: record_hire_or_not_selected, decide_duplicate, review_conflict_or_relationship, decide_appeal, decide_or_change_reward, prepare_payroll, export_or_pay_batch, change_program, publish_terms, manage_members, delete_job, delete_campaign, connect_recruiting_system, accept_terms_or_connect_messenger, object_to_a_decision, remove_my_link. |
| `preview_reward` | read | What a referral for one job earns, with the rule and the campaign behind it. |
| `refer_candidate` | outward | Refer someone for a job in the user's own name: the candidate gets one SMS and decides. |
| `resend_referral` | outward | Deliver a confirmed referral again to the recruiting system it belongs to, when the first delivery failed. |
| `search_records` | read | Search the organization's referral jobs visible to a recruiter. |
| `set_monthly_hires` | write | Enter the total hires of one Jalali month such as 1405-08, for a company without a connected recruiting system. |
| `set_my_preferences` | write | Replace the user's own settings: whether their name is on links and on the leaderboard, the channels they hear on and the language. |
| `set_my_relationship` | write | Record how the user knows the person they referred. |
| `share_job` | outward | Share a job where people already are, with nothing to copy. |
| `undo_referral_status` | write | Undo the last manual status change of a referral, within ten minutes and before anyone was told. |
| `update_campaign` | write | Change a campaign's name, jobs, dates, announcement text or channels. |
| `update_job` | write | Change a job's title, team, city, text, link or responsible people. |

## Actions of the pages

| Address | Tool | Class |
| --- | --- | --- |
| `GET /appeals` | `list_appeals` | read |
| `POST /appeals/{appeal_id}/decide` | `open_person_step` | read |
| `GET /ats-connections` | `get_sync_health` | read |
| `POST /ats-connections` | `open_person_step` | read |
| `DELETE /ats-connections/{connection_id}` | `open_person_step` | read |
| `GET /ats-connections/{connection_id}` | `get_sync_health` | read |
| `PATCH /ats-connections/{connection_id}` | `open_person_step` | read |
| `GET /campaigns` | `list_campaigns` | read |
| `POST /campaigns` | `create_campaign` | write |
| `DELETE /campaigns/{campaign_id}` | `open_person_step` | read |
| `GET /campaigns/{campaign_id}` | `get_campaign` | read |
| `PATCH /campaigns/{campaign_id}` | `update_campaign` | write |
| `POST /campaigns/{campaign_id}/announce` | `announce_campaign` | outward |
| `POST /campaigns/{campaign_id}/announcement-draft` | `draft_campaign_announcement` | read |
| `POST /campaigns/{campaign_id}/end` | `end_campaign` | outward |
| `GET /campaigns/{campaign_id}/stats` | `get_campaign_stats` | read |
| `GET /hiring-stats` | `list_monthly_hires` | read |
| `PUT /hiring-stats/{period}` | `set_monthly_hires` | write |
| `GET /jobs` | `list_jobs` | read |
| `POST /jobs` | `create_job` | write |
| `POST /jobs/bulk` | `change_jobs_status` | outward |
| `POST /jobs/import` | `add_suggested_jobs` | write |
| `GET /jobs/suggestions` | `list_job_suggestions` | read |
| `DELETE /jobs/{job_id}` | `open_person_step` | read |
| `GET /jobs/{job_id}` | `get_job` | read |
| `PATCH /jobs/{job_id}` | `update_job` | write |
| `GET /jobs/{job_id}/stats` | `get_job_stats` | read |
| `GET /leaderboard` | `get_leaderboard` | read |
| `POST /me/appeals` | `open_person_step` | read |
| `POST /me/channel-links` | `open_person_step` | read |
| `GET /me/jobs` | `list_referable_jobs` | read |
| `GET /me/preferences` | `get_my_preferences` | read |
| `PUT /me/preferences` | `set_my_preferences` | write |
| `GET /me/referrals` | `get_my_referrals` | read |
| `POST /me/referrals` | `refer_candidate` | outward |
| `GET /me/referrals/{referral_id}` | `get_referral_timeline` | read |
| `POST /me/referrals/{referral_id}/cancel` | `cancel_my_referral` | write |
| `POST /me/referrals/{referral_id}/relationship` | `set_my_relationship` | write |
| `GET /me/rewards` | `get_my_rewards` | read |
| `GET /me/share-links` | `list_my_share_links` | read |
| `POST /me/share-links` | `get_share_link` | write |
| `DELETE /me/share-links/{link_id}` | `open_person_step` | read |
| `GET /me/share-links/{link_id}` | `list_my_share_links` | read |
| `POST /me/share-links/{link_id}/drafts` | `draft_share_texts` | read |
| `POST /me/terms/accept` | `open_person_step` | read |
| `GET /members` | `list_members` | read |
| `POST /members` | `open_person_step` | read |
| `GET /members/{member_id}` | `get_member` | read |
| `PATCH /members/{member_id}` | `open_person_step` | read |
| `POST /members/{member_id}/points-adjustments` | `open_person_step` | read |
| `POST /members/{member_id}/reinstate` | `open_person_step` | read |
| `POST /members/{member_id}/resend-invite` | `open_person_step` | read |
| `POST /members/{member_id}/suspend` | `open_person_step` | read |
| `GET /payroll-batches` | `list_payroll_batches` | read |
| `POST /payroll-batches` | `open_person_step` | read |
| `PATCH /payroll-batches/{batch_id}` | `open_person_step` | read |
| `POST /payroll-batches/{batch_id}/export` | `open_person_step` | read |
| `POST /payroll-batches/{batch_id}/mark-paid` | `open_person_step` | read |
| `POST /payroll-batches/{batch_id}/reopen` | `open_person_step` | read |
| `GET /programs` | `list_programs` | read |
| `GET /programs/{program_id}` | `get_program` | read |
| `PATCH /programs/{program_id}` | `open_person_step` | read |
| `POST /programs/{program_id}/activate` | `open_person_step` | read |
| `POST /programs/{program_id}/archive` | `open_person_step` | read |
| `POST /programs/{program_id}/pause` | `open_person_step` | read |
| `POST /programs/{program_id}/reward-preview` | `preview_reward` | read |
| `GET /programs/{program_id}/reward-rules` | `list_reward_rules` | read |
| `POST /programs/{program_id}/reward-rules` | `open_person_step` | read |
| `GET /programs/{program_id}/terms` | `get_program_terms` | read |
| `POST /programs/{program_id}/terms` | `open_person_step` | read |
| `GET /referrals` | `list_referrals` | read |
| `GET /referrals/{referral_id}` | `get_referral` | read |
| `POST /referrals/{referral_id}/assign` | `assign_reviewer` | write |
| `POST /referrals/{referral_id}/conflict-review` | `open_person_step` | read |
| `POST /referrals/{referral_id}/duplicate-decision` | `open_person_step` | read |
| `GET /referrals/{referral_id}/notes` | `list_referral_notes` | read |
| `POST /referrals/{referral_id}/notes` | `add_referral_note` | write |
| `POST /referrals/{referral_id}/panel-exclusion` | `open_person_step` | read |
| `POST /referrals/{referral_id}/relationship-review` | `open_person_step` | read |
| `POST /referrals/{referral_id}/resend` | `resend_referral` | outward |
| `POST /referrals/{referral_id}/status` | `change_referral_status` | outward |
| `POST /referrals/{referral_id}/status/undo` | `undo_referral_status` | write |
| `GET /reports/campaigns` | `get_referral_report` | read |
| `GET /reports/channels` | `get_referral_report` | read |
| `GET /reports/fairness` | `get_fairness_report` | read |
| `GET /reports/funnel` | `get_referral_report` | read |
| `GET /reports/members` | `get_referral_report` | read |
| `GET /reports/overview` | `get_referral_report` | read |
| `GET /reports/rewards` | `get_referral_report` | read |
| `GET /review-queue` | `list_review_queue` | read |
| `DELETE /reward-rules/{rule_id}` | `open_person_step` | read |
| `PATCH /reward-rules/{rule_id}` | `open_person_step` | read |
| `GET /rewards` | `list_rewards` | read |
| `GET /rewards/forecast` | `get_reward_forecast` | read |
| `GET /rewards/{reward_id}` | `get_reward` | read |
| `PATCH /rewards/{reward_id}` | `open_person_step` | read |
| `POST /rewards/{reward_id}/approve` | `open_person_step` | read |
| `POST /rewards/{reward_id}/confirm-employment` | `open_person_step` | read |
| `POST /rewards/{reward_id}/hold` | `open_person_step` | read |
| `POST /rewards/{reward_id}/reject` | `open_person_step` | read |
| `POST /rewards/{reward_id}/release` | `open_person_step` | read |
| `POST /rewards/{reward_id}/void` | `open_person_step` | read |

## Without a tool

| Address | Reason |
| --- | --- |
| `GET /activity` | The audit trail with people's names stays on the page. |
| `GET /ats-connections/{connection_id}/deliveries` | `get_sync_health` counts what is waiting. |
| `POST /ats-connections/{connection_id}/deliveries/{delivery_id}/retry` | It needs the right to change connections (`moaref.ats:write`), which Resana's agents do not hold; asked for in the access list. `get_sync_health` says what failed. |
| `GET /ats-connections/{connection_id}/files` | Raw file bytes or a link to them: a tool never carries them. |
| `POST /ats-connections/{connection_id}/rotate-secret` | Developer settings with an address or a secret. |
| `POST /ats-connections/{connection_id}/status-import` | Raw file bytes or a link to them: a tool never carries them. |
| `GET /ats-connections/{connection_id}/status-import/{import_id}` | Raw file bytes or a link to them: a tool never carries them. |
| `POST /ats-connections/{connection_id}/test` | It needs the right to change connections (`moaref.ats:write`), which Resana's agents do not hold; asked for in the access list. `get_sync_health` says what failed. |
| `POST /exports` | Raw file bytes or a link to them: a tool never carries them. |
| `GET /exports/{export_id}` | Raw file bytes or a link to them: a tool never carries them. |
| `GET /invite-links` | It opens the program to people; a person makes and removes invitation links. |
| `POST /invite-links` | It opens the program to people; a person makes and removes invitation links. |
| `DELETE /invite-links/{link_id}` | It opens the program to people; a person makes and removes invitation links. |
| `GET /jobs/import/{import_id}` | `add_suggested_jobs` answers with the result. |
| `GET /jobs/{job_id}/preview` | The page shows how the job looks to candidates. |
| `GET /me` | The signed-in person; every call already carries who it is for. |
| `DELETE /me/channel-links/{channel}` | Disconnecting one's own messenger is done on the page. |
| `GET /me/share-links/{link_id}/card` | The addresses are part of `get_share_link`. |
| `POST /members/bulk` | Only a person does it for many people at once; the single steps have tools or pages. |
| `POST /members/import` | Raw file bytes or a link to them: a tool never carries them. |
| `GET /members/import/{import_id}` | Raw file bytes or a link to them: a tool never carries them. |
| `POST /members/join` | A person joins with the invitation they received. |
| `GET /payroll-batches/{batch_id}` | Names and amounts of everyone paid stay on the page. |
| `GET /payroll-batches/{batch_id}/file` | Raw file bytes or a link to them: a tool never carries them. |
| `GET /payroll-mappings` | How the payroll file is laid out; a person sets it on the payroll settings page. |
| `POST /payroll-mappings` | How the payroll file is laid out; a person sets it on the payroll settings page. |
| `DELETE /payroll-mappings/{mapping_id}` | How the payroll file is laid out; a person sets it on the payroll settings page. |
| `PATCH /payroll-mappings/{mapping_id}` | How the payroll file is laid out; a person sets it on the payroll settings page. |
| `POST /payroll-mappings/{mapping_id}/preview` | How the payroll file is laid out; a person sets it on the payroll settings page. |
| `POST /programs` | It needs the right to change programs (`moaref.programs:write`), which Resana's agents do not hold; asked for in the access list. |
| `GET /programs/{program_id}/acceptances` | Who accepted the terms is a record for HR's page. |
| `POST /programs/{program_id}/duplicate` | It needs the right to change programs (`moaref.programs:write`), which Resana's agents do not hold; asked for in the access list. |
| `GET /programs/{program_id}/terms/{version}` | Part of `get_program_terms`. |
| `GET /programs/{program_id}/terms/{version}/diff` | Compared by a person on the page. |
| `POST /referrals/bulk` | Only a person does it for many people at once; the single steps have tools or pages. |
| `GET /referrals/{referral_id}/resume-url` | Raw file bytes or a link to them: a tool never carries them. |
| `POST /rewards/bulk-approve` | Only a person does it for many people at once; the single steps have tools or pages. |
| `POST /rewards/bulk-confirm-employment` | Only a person does it for many people at once; the single steps have tools or pages. |
| `GET /saved-views` | A saved filter of a page; the list tools take the filters directly. |
| `POST /saved-views` | A saved filter of a page; the list tools take the filters directly. |
| `DELETE /saved-views/{view_id}` | A saved filter of a page; the list tools take the filters directly. |
| `GET /settings` | Settings about privacy, money or access; a person changes them on the settings page. |
| `PATCH /settings` | Settings about privacy, money or access; a person changes them on the settings page. |
| `GET /settings/bots` | Developer settings with an address or a secret. |
| `POST /settings/bots` | Developer settings with an address or a secret. |
| `POST /settings/bots/ping` | Developer settings with an address or a secret. |
| `DELETE /settings/bots/{connection_id}` | Developer settings with an address or a secret. |
| `POST /uploads` | Raw file bytes or a link to them: a tool never carries them. |
| `GET /webhooks` | Developer settings with an address or a secret. |
| `POST /webhooks` | Developer settings with an address or a secret. |
| `DELETE /webhooks/{webhook_id}` | Developer settings with an address or a secret. |
| `GET /webhooks/{webhook_id}` | Developer settings with an address or a secret. |
| `PATCH /webhooks/{webhook_id}` | Developer settings with an address or a secret. |
| `GET /webhooks/{webhook_id}/deliveries` | Developer settings with an address or a secret. |
| `POST /webhooks/{webhook_id}/rotate-secret` | Developer settings with an address or a secret. |
| `POST /webhooks/{webhook_id}/test` | Developer settings with an address or a secret. |
