"""JSON Schema of every event this product publishes (``contracts/events/``, attached to releases).

Each entry maps a CloudEvents ``type`` to the Pydantic model of its ``data``. Payloads carry ids
only — consumers fetch details through the API with their own permissions (README §7).

    python -m moaref_api.events.catalog contracts/events
"""

import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class EventData(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class JobRef(EventData):
    source: str
    id: str


class Actor(EventData):
    type: Literal["user", "system"]
    id: str | None


class ReferralSubmitted(EventData):
    """A candidate confirmed a referral (link apply or direct invitation)."""

    referral_id: str
    tenant_id: str
    program_id: str
    job_ref: JobRef
    campaign_id: str | None
    referrer_user_id: str | None
    mode: Literal["link", "direct", "mcp"]
    relationship_kind: str | None
    candidate_resana_user_id: str
    consent_grant_id: str
    credit: Literal["primary", "secondary", "none"]
    submitted_at: datetime


class ReferralStatusChanged(EventData):
    """A confirmed referral moved (ATS, HR, candidate or system); never the reason or the offer."""

    referral_id: str
    tenant_id: str
    from_: str | None = Field(alias="from")
    to: str
    coarse_status: Literal["received", "in_review", "interviewing", "hired", "closed"]
    source: Literal["ats", "hr", "candidate", "system"]
    ats_ref: str | None
    hire_date: date | None
    actor: Actor
    changed_at: datetime


class RewardApproved(EventData):
    """An approver (never the referrer, never whoever confirmed employment) approved a reward."""

    reward_id: str
    tenant_id: str
    referral_id: str
    referrer_user_id: str | None
    program_id: str
    approved_at: datetime


class RewardPaid(EventData):
    """The payroll run that included the reward was marked paid."""

    reward_id: str
    tenant_id: str
    referral_id: str
    payroll_batch_id: str
    period: str
    marked_paid_at: datetime


class PayrollBatchExported(EventData):
    """A payroll file is ready: fetch it with ``GET /v1/payroll-batches/{id}/file``."""

    payroll_batch_id: str
    tenant_id: str
    period: str
    version: int
    reward_count: int
    file_sha256: str | None
    exported_at: datetime


EVENTS: dict[str, type[EventData]] = {
    "moaref.referral.submitted": ReferralSubmitted,
    "moaref.referral.status_changed": ReferralStatusChanged,
    "moaref.reward.approved": RewardApproved,
    "moaref.reward.paid": RewardPaid,
    "moaref.payroll_batch.exported": PayrollBatchExported,
}


def schema_for(event_type: str, model: type[EventData]) -> dict[str, Any]:
    data = model.model_json_schema(by_alias=True)
    # pydantic's "#/$defs/…" references resolve against the document root: the definitions live
    # there, not inside ``data``, so the whole CloudEvent validates
    defs = data.pop("$defs", None)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"https://moaref.resana.ai/events/{event_type}.json",
        "title": event_type,
        "description": (model.__doc__ or "").strip(),
        **({"$defs": defs} if defs else {}),
        "type": "object",
        "required": ["specversion", "id", "source", "type", "time", "subject", "data"],
        "properties": {
            "specversion": {"const": "1.0"},
            "id": {"type": "string"},
            "source": {"type": "string", "format": "uri"},
            "type": {"const": event_type},
            "time": {"type": "string", "format": "date-time"},
            "subject": {"type": "string"},
            "tenantid": {"type": "string"},
            "datacontenttype": {"const": "application/json"},
            "data": data,
        },
    }


def main(out_dir: str = "contracts/events") -> None:
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    for event_type, model in sorted(EVENTS.items()):
        schema = json.dumps(schema_for(event_type, model), indent=2, ensure_ascii=False)
        (target / f"{event_type}.json").write_text(schema + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
