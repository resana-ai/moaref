"""A missing or different call must leave a person's one-shot approval available."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest


@pytest.mark.anyio
@pytest.mark.parametrize("arguments", [None, {}, {"reviewer": "member", "reason": None}])
async def test_check_forwards_call_to_grant_lookup(
    arguments: dict[str, Any] | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from resana_core.agents import policy
    from resana_core.api.v1_agents import PolicyIn

    body = PolicyIn(agent="assistant", run_id="run_1", arguments=arguments)
    consume = AsyncMock(return_value=None)
    monkeypatch.setattr(policy, "consume_grant", consume)
    monkeypatch.setattr(policy, "person_active", AsyncMock(return_value=True))
    monkeypatch.setattr(policy, "profile_for", AsyncMock(return_value=None))
    monkeypatch.setattr(policy, "used_today", AsyncMock(return_value=0))
    settings: Any = SimpleNamespace(
        agents_default_autonomy="suggest",
        agents_default_write_per_day=3,
        agents_default_outward_per_day=0,
    )
    session = AsyncMock()
    decision = await policy.check(
        session,
        settings,
        org_id="org_1",
        subject="usr_1",
        agent=body.agent,
        action="moaref.assign_reviewer",
        tool_class="write",
        run_id=body.run_id,
        arguments=body.arguments,
    )
    assert decision.decision == "approval"
    consume.assert_awaited_once_with(
        session,
        org_id="org_1",
        user_id="usr_1",
        agent="assistant",
        action="moaref.assign_reviewer",
        run_id="run_1",
        arguments=arguments,
    )
