"""Valkey away: what people do on the pages goes on and is still done once; reads of an assistant
go on; its change, which only the shared memory keeps from happening twice, is refused."""

import secrets
from typing import Any

import pytest
from httpx import AsyncClient

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture(autouse=True)
def nobody_there(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOAREF_REDIS_URL", "redis://127.0.0.1:1/0")


async def test_the_page_goes_on_and_only_an_agents_change_is_refused(client: AsyncClient) -> None:
    owner = {"authorization": "Bearer owner", "x-resana-org": "org_local"}

    async def tool(called: str, **arguments: Any) -> dict[str, Any]:
        answer = await client.post(
            "/mcp/",
            headers={
                **owner,
                "authorization": "Bearer owner|agent_1",
                "accept": "application/json, text/event-stream",
                "idempotency-key": "k1",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": called, "arguments": arguments},
            },
        )
        assert answer.status_code == 200, answer.text
        return dict(answer.json()["result"])

    async def names(path: str) -> list[str]:
        listed = await client.get(path, headers=owner)
        assert listed.status_code == 200, listed.text
        return [row["name"] for row in listed.json()["items"]]

    name = f"برنامه‌ی معرفی {secrets.token_hex(3)}"
    sent = {"name": name, "default_reward": {"amount": 150_000_000}}
    keyed = {**owner, "idempotency-key": "p1"}
    first = await client.post("/v1/programs", json=sent, headers=keyed)
    assert first.is_success, first.text
    again = await client.post("/v1/programs", json=sent, headers=keyed)
    assert again.json() == first.json()
    assert (await names("/v1/programs")).count(name) == 1

    assert not (await tool("list_programs")).get("isError")
    said = await tool(
        "create_campaign", program_id=first.json()["id"], name="پویش دستیار", multiplier=1.5
    )
    assert "nothing was done" in said["content"][0]["text"]
    assert "پویش دستیار" not in await names("/v1/campaigns")
