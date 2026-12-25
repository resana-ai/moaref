"""Employee receipts and appeals over the real tenant-scoped PostgreSQL role."""

import asyncio
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from moaref_support import PEOPLE
from sqlalchemy import select

from moaref_api.db import set_tenant, system_session
from moaref_api.ids import new_id
from moaref_api.models.member import Member
from moaref_api.models.program import Program, ReferableJob
from moaref_api.models.referral import Appeal, Referral
from moaref_api.models.reward import PointsEntry, Reward
from moaref_api.services.common import today_tehran
from moaref_api.services.privacy import ERASED_NAME, on_dsr

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
ORG = "org_receipts"


def headers(sub: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {sub}", "X-Resana-Org": ORG}


async def seed_receipts(app: FastAPI, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    out = {"program": new_id("prg"), "job": new_id("job")}
    now = datetime.now(UTC)
    today = today_tehran(now)
    async with app.state.sessionmaker() as session, session.begin():
        await set_tenant(session, ORG)
        session.add(Program(id=out["program"], tenant_id=ORG, name="Engineering", status="active"))
        session.add(
            ReferableJob(
                id=out["job"],
                tenant_id=ORG,
                title="Product designer",
                program_id=out["program"],
                status="open",
            )
        )
        for key, label in (("employee", "Mina K."), ("other", "Dana M.")):
            out[key] = "usr_" + secrets.token_hex(6)
            out[key + "_member"] = new_id("mem")
            monkeypatch.setitem(PEOPLE, out[key], (label, "member", "+989120000007"))
            session.add(
                Member(
                    id=out[key + "_member"],
                    tenant_id=ORG,
                    resana_user_id=out[key],
                    name=label,
                    status="active",
                    joined_at=now,
                )
            )
        for key, status, amount in (
            ("own", "eligible", 32_000_000),
            ("other_employee", "paid", 98_765_430),
            ("disputed", "rejected", 22_000_000),
            ("mismatch", "eligible", 98_765_431),
        ):
            owner = out["other_member"] if key == "other_employee" else out["employee_member"]
            beneficiary = out["other_member"] if key == "mismatch" else owner
            out[key] = new_id("ref")
            out[key + "_reward"] = new_id("rwd")
            session.add(
                Referral(
                    id=out[key],
                    tenant_id=ORG,
                    job_id=out["job"],
                    program_id=out["program"],
                    referrer_member_id=owner,
                    mode="link",
                    status="hired",
                    confirmed_at=now,
                    credit="primary",
                    candidate_display="Nima " + key[0].upper() + ".",
                    relationship={"kind": "friend"},
                )
            )
            session.add(
                Reward(
                    id=out[key + "_reward"],
                    tenant_id=ORG,
                    referral_id=out[key],
                    member_id=beneficiary,
                    program_id=out["program"],
                    amount_irr=amount,
                    amount_snapshot={
                        "base_irr": 20_000_000,
                        "amount_irr": 30_000_000,
                        "multiplier": "1.50",
                    }
                    if key == "own"
                    else {"base_irr": 20_000_000, "bonus_irr": 2_000_000, "amount_irr": 22_000_000},
                    status=status,
                    hire_date=today - timedelta(days=90),
                    eligible_at=today,
                    paid_at=now if status == "paid" else None,
                    reason="Insufficient payroll documentation" if status == "rejected" else None,
                    hold={"active": True, "kind": "manual", "reason": "internal evidence only"}
                    if key == "own"
                    else None,
                )
            )
            if key == "mismatch":
                session.add(
                    PointsEntry(
                        id=new_id("pnt"),
                        tenant_id=ORG,
                        member_id=beneficiary,
                        referral_id=out[key],
                        reason="hired",
                        points=965,
                    )
                )
    return out


async def test_only_own_figures_and_safe_next_steps(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = await seed_receipts(app, monkeypatch)
    own = headers(ids["employee"])
    rewards = await client.get("/v1/me/rewards", headers=own)
    assert rewards.status_code == 200, rewards.text
    assert "9876543" not in rewards.text
    assert "internal evidence" not in rewards.text
    items = {row["id"]: row for row in rewards.json()["rewards"]}
    assert items.keys() == {ids["own_reward"], ids["disputed_reward"]}
    row = items[ids["own_reward"]]
    assert row["amount"]["amount"] == 32_000_000
    assert row["receipt"] == {
        "milestone": "probation",
        "base": {"amount": 20_000_000, "currency": "IRR"},
        "multiplier": "1.50",
        "calculated": {"amount": 30_000_000, "currency": "IRR"},
        "bonus": None,
        "blocker": "review",
    }
    assert items[ids["disputed_reward"]]["receipt"]["bonus"]["amount"] == 2_000_000
    assert items[ids["disputed_reward"]]["can_appeal_rejection"]
    referral = "/v1/me/referrals/" + row["referral_id"]
    assert (await client.get(referral, headers=own)).json()["reward"]["id"] == row["id"]
    assert (await client.get(referral, headers=headers(ids["other"]))).status_code == 404
    mismatch = await client.get("/v1/me/referrals/" + ids["mismatch"], headers=own)
    assert mismatch.status_code == 200
    assert mismatch.json()["reward"] is None
    assert not mismatch.json()["can_appeal"]
    assert mismatch.json()["points"] == 0


async def test_appeal_retry_review_target_and_decision(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = await seed_receipts(app, monkeypatch)
    current = headers(ids["employee"])
    key = {**current, "Idempotency-Key": secrets.token_hex(12)}
    path = "/v1/me/appeals"
    body = {
        "subject": "reward_rejection",
        "referral_id": ids["disputed"],
        "reward_id": ids["disputed_reward"],
        "body": "Please review payroll status",
        "supporting_info": "Payroll receipt 123-IR",
    }
    assert (await client.post(path, headers=headers(ids["other"]), json=body)).status_code == 404
    assert (
        await client.post(path, headers=current, json={**body, "referral_id": ids["own"]})
    ).status_code == 404
    first = await client.post(path, headers=key, json=body)
    assert first.status_code == 201, first.text
    again = await client.post(path, headers=key, json=body)
    assert again.headers["Idempotent-Replayed"] == "true"
    assert first.json() == again.json()
    assert (await client.post(path, headers=current, json=body)).status_code == 409
    assert (
        await client.post(path, headers=key, json={**body, "supporting_info": "Other evidence"})
    ).status_code == 422
    appeal = first.json()["id"]
    detail = "/v1/me/referrals/" + ids["disputed"]
    out = (await client.get(detail, headers=current)).json()
    assert "reward_rejection" not in out["can_appeal"]
    assert len(out["appeals"]) == 1
    entry = out["appeals"][0]
    assert entry["review_due_on"] == (today_tehran() + timedelta(days=7)).isoformat()
    assert entry["supporting_info"] == body["supporting_info"]
    assert (await client.get(detail, headers=headers(ids["other"]))).status_code == 404
    assert (
        body["supporting_info"] not in (await client.get("/v1/me/referrals", headers=current)).text
    )
    async with app.state.sessionmaker() as session, session.begin():
        await set_tenant(session, ORG)
        rows = (
            await session.scalars(select(Appeal).where(Appeal.referral_id == ids["disputed"]))
        ).all()
        assert len(rows) == 1
        assert body["supporting_info"] not in rows[0].supporting_info_enc
    listing = (await client.get("/v1/me/rewards", headers=current)).json()["rewards"]
    receipt = next(r for r in listing if r["id"] == body["reward_id"])
    assert receipt["receipt"]["blocker"] == "appeal"
    assert not receipt["can_appeal_rejection"]
    final = await client.post(
        "/v1/appeals/" + appeal + "/decide",
        headers=headers("owner"),
        json={"decision": "upheld", "reason": "Confirmed by payroll"},
    )
    assert final.status_code == 200, final.text
    updated = (await client.get(detail, headers=current)).json()
    assert updated["reward"]["status"] == "eligible"
    resolved = updated["appeals"][0]
    assert resolved["status"] == "upheld"
    assert resolved["reason"] == "Confirmed by payroll"
    assert resolved["decided_at"]
    assert not resolved["review_due_on"]
    assert "decided_by" not in resolved


async def test_two_keys_cannot_create_two_appeals(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = await seed_receipts(app, monkeypatch)

    async def send() -> int:
        response = await client.post(
            "/v1/me/appeals",
            headers={**headers(ids["employee"]), "Idempotency-Key": secrets.token_hex(12)},
            json={
                "subject": "reward_amount",
                "reward_id": ids["own_reward"],
                "body": "Please verify the multiplier.",
            },
        )
        return response.status_code

    assert sorted(await asyncio.gather(send(), send())) == [201, 409]


async def test_support_follows_own_export_and_erasure(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch, core: Any
) -> None:
    ids = await seed_receipts(app, monkeypatch)

    async def file(who: str, reward: str, evidence: str) -> str:
        posted = await client.post(
            "/v1/me/appeals",
            headers=headers(ids[who]),
            json={
                "subject": "reward_amount",
                "reward_id": ids[reward],
                "body": "Please verify the campaign.",
                "supporting_info": evidence,
            },
        )
        assert posted.status_code == 201, posted.text
        return str(posted.json()["id"])

    first = await file("employee", "own_reward", "Payroll entry 42")
    second = await file("other", "mismatch_reward", "Unrelated reference")
    request = {
        "data": {
            "subject": {"user_id": ids["employee"]},
            "dsr_id": "dsr_" + secrets.token_hex(6),
            "kind": "access",
        }
    }
    async with system_session(app.state.sessionmaker) as session:
        await on_dsr(session, core, request)
    exported = next(payload["content"] for name, payload in core.sent if name == "upload_bytes")
    entries = json.loads(exported)["memberships"][0]["appeals"]
    assert len(entries) == 1
    assert entries[0]["supporting_info"] == "Payroll entry 42"
    assert b"Unrelated reference" not in exported
    deletion = {"data": {**request["data"], "kind": "delete"}}
    async with system_session(app.state.sessionmaker) as session:
        await on_dsr(session, core, deletion)
    async with app.state.sessionmaker() as session, session.begin():
        await set_tenant(session, ORG)
        erased = await session.get(Appeal, first)
        unaffected = await session.get(Appeal, second)
        assert erased.body == ERASED_NAME
        assert erased.supporting_info_enc is None
        assert unaffected.supporting_info_enc
        assert await session.get(Reward, ids["own_reward"]) is not None
