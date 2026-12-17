"""Which tool does each action of the pages, or why none does; ``docs/agent-actions.md`` is written
from here and a test compares it with the API's routes."""

from moaref_api.mcp.catalog import ACTIONS
from moaref_api.mcp.tools import CATALOG

STEP = "open_person_step"
REPORT = "get_referral_report"
OTHER_TOOLS = {
    "GET /me/jobs": "list_referable_jobs",
    "POST /me/share-links": "get_share_link",
    "GET /me/share-links": "list_my_share_links",
    "GET /me/share-links/{link_id}": "list_my_share_links",
    "GET /me/referrals": "get_my_referrals",
    "POST /me/referrals": "refer_candidate",
    "GET /me/referrals/{referral_id}": "get_referral_timeline",
    "POST /me/referrals/{referral_id}/cancel": "cancel_my_referral",
    "GET /me/rewards": "get_my_rewards",
    "GET /leaderboard": "get_leaderboard",
    "GET /referrals": "list_referrals",
    "POST /referrals/{referral_id}/notes": "add_referral_note",
    "POST /referrals/{referral_id}/assign": "assign_reviewer",
    "GET /appeals": "list_appeals",
    "GET /campaigns": "list_campaigns",
    "POST /campaigns": "create_campaign",
    "POST /campaigns/{campaign_id}/announce": "announce_campaign",
    "GET /programs": "list_programs",
    "GET /rewards": "list_rewards",
    "GET /rewards/forecast": "get_reward_forecast",
    "GET /ats-connections": "get_sync_health",
    "GET /ats-connections/{connection_id}": "get_sync_health",
    "GET /reports/overview": REPORT,
    "GET /reports/funnel": REPORT,
    "GET /reports/members": REPORT,
    "GET /reports/rewards": REPORT,
    "GET /reports/campaigns": REPORT,
    "GET /reports/channels": REPORT,
    # a person decides or does these; the tool returns the page
    "DELETE /me/share-links/{link_id}": STEP,
    "POST /me/terms/accept": STEP,
    "POST /me/appeals": STEP,
    "POST /me/channel-links": STEP,
    "DELETE /jobs/{job_id}": STEP,
    "DELETE /campaigns/{campaign_id}": STEP,
    "POST /referrals/{referral_id}/duplicate-decision": STEP,
    "POST /referrals/{referral_id}/panel-exclusion": STEP,
    "POST /referrals/{referral_id}/conflict-review": STEP,
    "POST /referrals/{referral_id}/relationship-review": STEP,
    "POST /appeals/{appeal_id}/decide": STEP,
    "PATCH /rewards/{reward_id}": STEP,
    "POST /rewards/{reward_id}/confirm-employment": STEP,
    "POST /rewards/{reward_id}/approve": STEP,
    "POST /rewards/{reward_id}/reject": STEP,
    "POST /rewards/{reward_id}/void": STEP,
    "POST /rewards/{reward_id}/hold": STEP,
    "POST /rewards/{reward_id}/release": STEP,
    "POST /payroll-batches": STEP,
    "PATCH /payroll-batches/{batch_id}": STEP,
    "POST /payroll-batches/{batch_id}/export": STEP,
    "POST /payroll-batches/{batch_id}/reopen": STEP,
    "POST /payroll-batches/{batch_id}/mark-paid": STEP,
    "PATCH /programs/{program_id}": STEP,
    "POST /programs/{program_id}/activate": STEP,
    "POST /programs/{program_id}/pause": STEP,
    "POST /programs/{program_id}/archive": STEP,
    "POST /programs/{program_id}/reward-rules": STEP,
    "PATCH /reward-rules/{rule_id}": STEP,
    "DELETE /reward-rules/{rule_id}": STEP,
    "POST /programs/{program_id}/terms": STEP,
    "POST /members": STEP,
    "PATCH /members/{member_id}": STEP,
    "POST /members/{member_id}/resend-invite": STEP,
    "POST /members/{member_id}/suspend": STEP,
    "POST /members/{member_id}/reinstate": STEP,
    "POST /members/{member_id}/points-adjustments": STEP,
    "POST /ats-connections": STEP,
    "PATCH /ats-connections/{connection_id}": STEP,
    "DELETE /ats-connections/{connection_id}": STEP,
}
FILE = "Raw file bytes or a link to them: a tool never carries them."
DEVELOPER = "Developer settings with an address or a secret."
MANY = "Only a person does it for many people at once; the single steps have tools or pages."
PROGRAMS = (
    "It needs the right to change programs (`moaref.programs:write`), which Resana's agents do "
    "not hold; asked for in the access list."
)
MEMBERS = "It opens the program to people; a person makes and removes invitation links."
ATS = (
    "It needs the right to change connections (`moaref.ats:write`), which Resana's agents do not "
    "hold; asked for in the access list. `get_sync_health` says what failed."
)
SETTINGS = "Settings about privacy, money or access; a person changes them on the settings page."
MAPPING = "How the payroll file is laid out; a person sets it on the payroll settings page."
VIEW = "A saved filter of a page; the list tools take the filters directly."
NO_TOOL = {
    "GET /me": "The signed-in person; every call already carries who it is for.",
    "GET /me/share-links/{link_id}/card": "The addresses are part of `get_share_link`.",
    "DELETE /me/channel-links/{channel}": "Disconnecting one's own messenger is done on the page.",
    "POST /uploads": FILE,
    "GET /jobs/import/{import_id}": "`add_suggested_jobs` answers with the result.",
    "GET /jobs/{job_id}/preview": "The page shows how the job looks to candidates.",
    "POST /members/import": FILE,
    "GET /members/import/{import_id}": FILE,
    "POST /members/bulk": MANY,
    "POST /members/join": "A person joins with the invitation they received.",
    "GET /invite-links": MEMBERS,
    "POST /invite-links": MEMBERS,
    "DELETE /invite-links/{link_id}": MEMBERS,
    "POST /programs": PROGRAMS,
    "POST /programs/{program_id}/duplicate": PROGRAMS,
    "GET /programs/{program_id}/terms/{version}": "Part of `get_program_terms`.",
    "GET /programs/{program_id}/terms/{version}/diff": "Compared by a person on the page.",
    "GET /programs/{program_id}/acceptances": "Who accepted the terms is a record for HR's page.",
    "POST /referrals/bulk": MANY,
    "GET /referrals/{referral_id}/resume-url": FILE,
    "POST /rewards/bulk-confirm-employment": MANY,
    "POST /rewards/bulk-approve": MANY,
    "GET /payroll-batches/{batch_id}": "Names and amounts of everyone paid stay on the page.",
    "GET /payroll-batches/{batch_id}/file": FILE,
    "GET /payroll-mappings": MAPPING,
    "POST /payroll-mappings": MAPPING,
    "PATCH /payroll-mappings/{mapping_id}": MAPPING,
    "DELETE /payroll-mappings/{mapping_id}": MAPPING,
    "POST /payroll-mappings/{mapping_id}/preview": MAPPING,
    "POST /exports": FILE,
    "GET /exports/{export_id}": FILE,
    "GET /saved-views": VIEW,
    "POST /saved-views": VIEW,
    "DELETE /saved-views/{view_id}": VIEW,
    "POST /ats-connections/{connection_id}/test": ATS,
    "GET /ats-connections/{connection_id}/deliveries": "`get_sync_health` counts what is waiting.",
    "POST /ats-connections/{connection_id}/deliveries/{delivery_id}/retry": ATS,
    "POST /ats-connections/{connection_id}/rotate-secret": DEVELOPER,
    "GET /ats-connections/{connection_id}/files": FILE,
    "POST /ats-connections/{connection_id}/status-import": FILE,
    "GET /ats-connections/{connection_id}/status-import/{import_id}": FILE,
    "GET /settings": SETTINGS,
    "PATCH /settings": SETTINGS,
    "GET /settings/bots": DEVELOPER,
    "POST /settings/bots": DEVELOPER,
    "DELETE /settings/bots/{connection_id}": DEVELOPER,
    "POST /settings/bots/ping": DEVELOPER,
    "GET /webhooks": DEVELOPER,
    "POST /webhooks": DEVELOPER,
    "GET /webhooks/{webhook_id}": DEVELOPER,
    "PATCH /webhooks/{webhook_id}": DEVELOPER,
    "DELETE /webhooks/{webhook_id}": DEVELOPER,
    "POST /webhooks/{webhook_id}/test": DEVELOPER,
    "POST /webhooks/{webhook_id}/rotate-secret": DEVELOPER,
    "GET /webhooks/{webhook_id}/deliveries": DEVELOPER,
    "GET /activity": "The audit trail with people's names stays on the page.",
}


def covered() -> dict[str, tuple[str, str]]:
    found = {route: (tool, CATALOG[tool][0].value) for route, tool in OTHER_TOOLS.items()}
    for action in ACTIONS.values():
        found[action.route] = (action.name, action.kind)
    return found


def document(described: dict[str, str]) -> str:
    """``described``: each tool's description, as the MCP server lists it."""
    lines = [
        "# What an assistant can do in Moaref",
        "",
        "Written by `python scripts/agent_actions.py` from `apps/api/src/moaref_api/mcp`. A test "
        "compares it with the API's routes, so a new action needs a tool or a reason.",
        "",
        "Classes: `read` looks. `write` changes something inside the company. `outward` reaches "
        "another person or changes what they see, and waits for a person's yes in Resana. "
        "`critical` is a person's own decision: the tool only returns the page.",
        "",
        f"Tools: {len(described)}.",
        "",
        "## Tools",
        "",
        "| Tool | Class | What it does |",
        "| --- | --- | --- |",
    ]
    for name in sorted(described):
        first = " ".join(described[name].split()).split(". ")[0].rstrip(".").replace("|", "/")
        lines.append(f"| `{name}` | {CATALOG[name][0].value} | {first}. |")
    lines += [
        "",
        "## Actions of the pages",
        "",
        "| Address | Tool | Class |",
        "| --- | --- | --- |",
    ]
    for route, (tool, kind) in sorted(covered().items(), key=lambda x: x[0].split(" ")[::-1]):
        lines.append(f"| `{route}` | `{tool}` | {kind} |")
    lines += ["", "## Without a tool", "", "| Address | Reason |", "| --- | --- |"]
    for route, reason in sorted(NO_TOOL.items(), key=lambda x: x[0].split(" ")[::-1]):
        lines.append(f"| `{route}` | {reason} |")
    return "\n".join(lines) + "\n"
