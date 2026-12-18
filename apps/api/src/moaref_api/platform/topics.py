"""Which of Core's notice topics each template belongs to.

A person chooses once in Core, by topic, what also reaches their e-mail, chats and phone
(``topic`` on ``POST /notifications``). A template without a topic stays in the bell and in the
channels it names.
"""

TOPICS = {
    "already_referred": "candidate_step",
    "appeal_decided": "candidate_step",
    "appeal_new": "approval_requested",
    "campaign_ending": "deadline",
    "campaign_started": "job_match",
    "candidate_confirmed": "candidate_step",
    "connection_failing": "deadline",
    "credit_decided": "candidate_step",
    "delivery_failed": "deadline",
    "hiring_stats_reminder": "deadline",
    "job_closed": "candidate_step",
    "member_left_with_reward": "approval_requested",
    "new_referral": "application_received",
    "payroll_draft": "approval_requested",
    "payroll_ready": "deadline",
    "referral_confirmed_referrer": "candidate_step",
    "referral_not_done": "candidate_step",
    "referral_status": "candidate_step",
    "referral_status_digest": "candidate_step",
    "reward_approved": "offer_decision",
    "reward_eligible": "approval_requested",
    "reward_paid": "offer_decision",
    "reward_rejected": "offer_decision",
    "rewards_due": "approval_requested",
    "stale_referrals": "deadline",
    "stale_weekly": "deadline",
    "terms_published": "deadline",
    "unknown_stage": "deadline",
}


def topic_of(template: str | None) -> str | None:
    return TOPICS.get((template or "").rpartition(".")[2])
