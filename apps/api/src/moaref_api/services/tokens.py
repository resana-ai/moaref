"""Single-use link tokens (candidate invitations, candidate status pages, member invitations).

A token is an HMAC of the row it opens, keyed by the service secret: the database keeps only its
hash, Kafka never sees it, and the worker re-derives the same token when it sends the message —
so a reminder carries the same link as the first SMS. Changing the stamp (a resend, a decline)
retires the old link.
"""

import base64
import hashlib
import hmac
from datetime import datetime

from moaref_api.models.member import MemberInvitation
from moaref_api.models.referral import CandidateInvite, Referral
from moaref_api.services.common import secret
from moaref_common.crypto import derive_key


def derive(kind: str, tenant_id: str, ref: str, stamp: str) -> str:
    key = derive_key(secret(), "link-token", kind)
    mac = hmac.new(key, f"{tenant_id}:{ref}:{stamp}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def _micros(at: datetime | None) -> str:
    return str(int(at.timestamp() * 1_000_000)) if at else "0"


def candidate_invite(invite: CandidateInvite) -> str:
    return derive("candidate-invite", invite.tenant_id, invite.referral_id, _micros(invite.sent_at))


def candidate_status(referral: Referral) -> str:
    return derive(
        "candidate-status", referral.tenant_id, referral.id, _micros(referral.confirmed_at)
    )


def member_invite(invitation: MemberInvitation) -> str:
    return derive("member-invite", invitation.tenant_id, invitation.id, str(invitation.sent_count))
