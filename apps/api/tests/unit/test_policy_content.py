"""An action a person approved in Resana goes through once, whoever asked the person: Core's
gateway (the arguments as they arrived) or Moaref (its masked card)."""

import json
from typing import Any, cast

import pytest
from mcp.server.mcpserver.exceptions import ToolError

from moaref_api.mcp import (
    Authority,
    Clearance,
    Proposal,
    Server,
    ToolDeps,
    build_mcp,
    gate,
)
from moaref_api.platform.models import PolicyCheck
from moaref_api.security import Principal
from moaref_api.settings import get_settings

pytestmark = pytest.mark.anyio
ACTION = "moaref.refer_candidate"


class Core:
    """Core's rule for a held action: a person's yes leaves one pass, for exactly the content that
    was approved (a null field is a missing one); ``checks`` is what the product asked with."""

    def __init__(self) -> None:
        self.checks: list[dict[str, Any]] = []
        self.approvals: dict[str, dict[str, Any]] = {}
        self.passes: list[tuple[str, str]] = []

    @staticmethod
    def content(value: dict[str, Any]) -> str:
        return json.dumps({k: v for k, v in value.items() if v is not None}, sort_keys=True)

    def approve(self, approval_id: str, content: dict[str, Any]) -> None:
        self.passes.append((approval_id, self.content(content)))

    async def policy_check(self, **asked: Any) -> PolicyCheck:
        self.checks.append(asked)
        for entry in self.passes:
            if entry[1] == self.content(asked["arguments"]):
                self.passes.remove(entry)
                return PolicyCheck(decision="allow", approval_id=entry[0])
        return PolicyCheck(decision="approval")

    async def request_approval(self, *, key: str, payload: dict[str, Any], **_: Any) -> Any:
        fresh = {"id": f"apv_{len(self.approvals)}", "status": "pending", "payload": payload}
        return self.approvals.setdefault(key, fresh)

    async def get_approval(self, approval_id: str, org_id: str) -> dict[str, Any] | None:
        return next((a for a in self.approvals.values() if a["id"] == approval_id), None)

    async def approval_outcome(self, **_: Any) -> None:
        return None

    def decide(self, approval_id: str, edits: dict[str, Any] | None = None) -> None:
        row = next(a for a in self.approvals.values() if a["id"] == approval_id)
        row |= {"status": "approved", "approved_payload": {**row["payload"], **(edits or {})}}
        self.approve(approval_id, row["approved_payload"])


@pytest.fixture
def core() -> Core:
    return Core()


def _server(core: Core, *, via_core: bool = False) -> Server:
    server = Server("test")
    deps = ToolDeps(sessionmaker=cast(Any, None), platform=cast(Any, core))
    agent = Principal(
        sub="usr_1",
        scopes=frozenset(),
        org_id="org_1",
        agent="resana.copilot",
        run_id="run_1",
        via_core=via_core,
    )

    @server.tool()
    async def refer(mobile: str, note: str = "a default", tag: str | None = None) -> dict[str, Any]:
        proposal = Proposal(
            fixed={"mobile": mobile}, shown={"mobile": "0912***0101"}, editable={"note": note}
        )
        cleared = await gate(
            deps, agent, authority=Authority.OUTWARD, action=ACTION, proposal=proposal
        )
        if isinstance(cleared, Clearance):
            return {"status": "done", "note": cleared.edits.get("note", note)}
        return cleared

    return server


async def _call(server: Server, **arguments: Any) -> dict[str, Any]:
    result = await server.call_tool("refer", arguments)
    return cast(dict[str, Any], json.loads(result.content[0].text))


async def test_a_call_cores_gateway_asked_about_goes_through_once(core: Core) -> None:
    server = _server(core, via_core=True)
    sent = {"mobile": "09125550101", "tag": None}
    core.approve("apv_core", {"mobile": "09125550101"})
    assert await _call(server, **sent) == {"status": "done", "note": "a default"}
    assert core.checks[0]["arguments"] == sent, "as they arrived, without Moaref's default"
    assert core.checks[0]["run_id"] == "run_1"
    assert (await _call(server, **sent))["status"] == "pending_approval"


async def test_a_call_moaref_asked_about_goes_through_once_with_the_edit(core: Core) -> None:
    server = _server(core)
    sent = {"mobile": "09125550101"}
    held = await _call(server, **sent)
    assert held["status"] == "pending_approval"
    assert await _call(server, **sent) == held, "asked again before the answer, it is one request"
    assert "9125550101" not in json.dumps(core.approvals), "Core sees only the masked number"
    core.decide(held["approval_id"], {"note": "corrected"})
    assert await _call(server, **sent) == {"status": "done", "note": "corrected"}
    again = await _call(server, **sent)
    assert again["status"] == "pending_approval"
    assert again["approval_id"] != held["approval_id"]


async def test_a_yes_for_one_person_is_no_yes_for_another(core: Core) -> None:
    server = _server(core)
    held = await _call(server, mobile="09125550101")
    core.decide(held["approval_id"])
    other = await _call(server, mobile="09125550102")
    assert other["status"] == "pending_approval"
    assert other["approval_id"] != held["approval_id"]
    assert (await _call(server, mobile="09125550101"))["status"] == "done"


async def test_another_number_with_the_same_mask_is_refused(core: Core) -> None:
    """The card shows a masked number, which two people can share; the keyed fingerprint beside it
    binds the yes to the exact one, even if Core let the other call through."""
    server = _server(core)
    held = await _call(server, mobile="09125550101")
    core.decide(held["approval_id"])

    async def allow(**asked: Any) -> PolicyCheck:
        return PolicyCheck(decision="allow", approval_id=held["approval_id"])

    core.policy_check = allow  # type: ignore[method-assign]
    with pytest.raises(ToolError, match="approval-mismatch"):
        await _call(server, mobile="09129990101")
    approved = core.approvals[next(iter(core.approvals))]["payload"]
    assert approved["mobile"] == "0912***0101"
    assert len(approved["fingerprint"]) == 64


async def test_a_refused_call_does_nothing(core: Core) -> None:
    held = await _call(_server(core), mobile="09125550101")
    next(iter(core.approvals.values()))["status"] = "rejected"
    assert held["status"] == "pending_approval"
    with pytest.raises(ToolError, match="approval-declined"):
        await _call(_server(core), mobile="09125550101")


def test_the_real_server_keeps_the_arguments() -> None:
    server, _ = build_mcp(
        get_settings(), ToolDeps(sessionmaker=cast(Any, None), platform=cast(Any, None))
    )
    assert isinstance(server, Server)
