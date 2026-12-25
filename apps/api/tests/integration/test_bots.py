"""The organisation's bot through Resana Core (ADR 0016), and fan-out keys of notifications.

What runs against the real Core here: connecting a bot (Core asks Telegram's live Bot API, which
refuses a revoked token), Core's signed ping to Moaref's hook over HTTP, the hook's checks on a
delivery Core really signed, replies and button answers refused for a connection Moaref does not
have, and notifications reaching two people once each.

Needs a real bot token, not verified here: a bot Core accepts, an update from a person reaching
the hook, and the reply reaching their chat.
"""

import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import select

from moaref_api.db import system_session, tenant_session
from moaref_api.errors import Problem
from moaref_api.models.member import BotConnection, ChannelLinkToken, Member
from moaref_api.models.referral import Referral
from moaref_api.platform import Platform
from moaref_api.platform.models import Notification, Recipient
from moaref_api.services import bot, messenger, sender
from moaref_api.services.notify import member_channels

from .helpers import join_member, make_job, make_program

pytestmark = [pytest.mark.integration, pytest.mark.anyio, pytest.mark.usefixtures("clean_db")]
AsUser = Callable[..., Any]
Inbox = Any  # conftest.Inbox
Recorder = Any  # conftest.Recorder
HOOK = "/v1/hooks/messenger"


async def test_a_member_needs_the_organisations_bot_for_a_deep_link(
    app: FastAPI, client: AsyncClient, as_user: AsUser
) -> None:
    await make_program(client, as_user)
    await join_member(app, client, as_user)
    as_user("usr_member")
    refused = await client.post("/v1/me/channel-links", json={"channel": "telegram"})
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "bot_not_connected"
    as_user("usr_admin")
    assert (await client.get("/v1/settings/bots")).json() == []


async def test_telegram_refuses_a_revoked_bot_token_through_core(
    client: AsyncClient, as_user: AsUser
) -> None:
    """Core checks the token with the live Bot API (``getMe``): Telegram answers 401, Core 422
    ``connection_invalid_token``, Moaref 422 ``bot-token-invalid``, and nothing is stored."""
    as_user("usr_admin")
    refused = await client.post(
        "/v1/settings/bots",
        json={"provider": "telegram", "bot_token": "123456789:revoked-0123456789abcdef"},
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == "bot_token_invalid"
    assert "revoked-0123456789abcdef" not in refused.text
    assert (await client.get("/v1/settings/bots")).json() == []
    # only the organisation's owner or admins connect a bot, and only a person
    as_user("usr_recruiter")
    not_admin = await client.post(
        "/v1/settings/bots",
        json={"provider": "telegram", "bot_token": "123456789:revoked-0123456789abcdef"},
    )
    assert not_admin.status_code == 403
    malformed = await client.post(
        "/v1/settings/bots", json={"provider": "telegram", "bot_token": "not a token"}
    )
    assert malformed.status_code in {403, 422}


async def test_core_pings_moarefs_hook_over_http_and_moaref_answers(
    client: AsyncClient, as_user: AsUser, served: str
) -> None:
    """Black box: Core's worker posts its signed ``{type: ping}`` to the hook in the manifest
    (Moaref's API served on a real port), and reports Moaref's answer."""
    as_user("usr_admin")
    pinged = await client.post("/v1/settings/bots/ping")
    assert pinged.status_code == 200, pinged.text
    assert pinged.json() | {"id": None} == {
        "id": None,
        "status": "delivered",
        "response_status": 200,
        "error": None,
    }
    as_user("usr_member")
    assert (await client.post("/v1/settings/bots/ping")).status_code == 403


async def test_the_hook_checks_what_core_signed(
    app: FastAPI, client: AsyncClient, as_user: AsUser, recorder: Recorder, people: Any
) -> None:
    """A ping Core really signed, kept by the receiver where Core expects Moaref: its exact body
    and token pass the hook; a changed body, no token or a person's token do not; and the hook
    token is no access token."""
    as_user("usr_admin")
    pinged = await client.post("/v1/settings/bots/ping")
    assert pinged.status_code == 200, pinged.text
    assert pinged.json()["status"] == "delivered"
    (delivery,) = recorder.received(HOOK)
    body = delivery["body"].encode()
    authorization = delivery["headers"]["authorization"]
    sent = json.loads(body)
    assert sent | {"id": None} == {
        "type": "ping",
        "id": None,
        "org_id": people.org("org_test"),
        "product": "moaref",
    }
    assert delivery["headers"]["resana-event"] == "ping"
    hook = {"Authorization": authorization, "Content-Type": "application/json"}
    taken = await client.post(HOOK, content=body, headers=hook)
    assert taken.status_code == 200, taken.text
    assert taken.json() == {"ok": True}
    changed = body.replace(b'"ping"', b'"update"')
    assert (await client.post(HOOK, content=changed, headers=hook)).status_code == 401
    assert (await client.post(HOOK, content=body + b" ", headers=hook)).status_code == 401
    unsigned = {"Content-Type": "application/json", "Authorization": ""}
    assert (await client.post(HOOK, content=body, headers=unsigned)).status_code == 401
    as_user("usr_admin")  # the person's own access token (Moaref's audience) is no hook token
    person = await client.post(HOOK, content=body, headers={"Content-Type": "application/json"})
    assert person.status_code == 401
    # the hook token carries audience moaref, but it is not an access token
    me = await client.get("/v1/me", headers={"Authorization": authorization})
    assert me.status_code == 401
    assert me.json()["code"] == "invalid_token"


async def test_each_update_is_handled_once(app: FastAPI, people: Any) -> None:
    org = people.org("org_test")
    async with tenant_session(app.state.sessionmaker, org) as session:
        first = await messenger.take(session, tenant_id=org, connection_id="conn_x", update_id=7001)
        again = await messenger.take(session, tenant_id=org, connection_id="conn_x", update_id=7001)
        other = await messenger.take(session, tenant_id=org, connection_id="conn_y", update_id=7001)
    assert (first, again, other) == (True, False, True)
    async with system_session(app.state.sessionmaker) as session:
        assert await messenger.forget_updates(session) == 0  # nothing old enough yet


async def test_replies_and_answers_go_only_through_moarefs_own_connection(
    platform: Platform, people: Any
) -> None:
    """Core's reply and button-answer routes with Moaref's service token (core.connectors:use):
    a connection Core did not make for Moaref in this organisation is not found."""
    org = people.org("org_test")
    with pytest.raises(Problem) as reply:
        await platform.bot_reply(
            org_id=org,
            connection_id="conn_0000000000000000000000000",
            update_id=1,
            text="سلام",
            buttons=messenger.core_buttons(bot.MENU),
            key="moaref-reply:test:1",
        )
    assert reply.value.status == 404
    with pytest.raises(Problem) as answer:
        await platform.answer_callback(
            org_id=org,
            connection_id="conn_0000000000000000000000000",
            callback_query_id="4382",
        )
    assert answer.value.status == 404


async def test_a_notice_names_the_organisations_bot(platform: Platform, people: Any) -> None:
    """A member's Bale or Telegram copy goes through the organisation's own bot, which Core checks:
    a connection that is not Moaref's in this organisation is refused."""
    with pytest.raises(Problem) as refused:
        await platform.notify(
            Notification(
                recipient=Recipient(user_id=people.uid("usr_member"), chat_id="5550001"),
                template="moaref.job_closed",
                data={"job_id": "job_x"},
                channels=["telegram"],
                org_id=people.org("org_test"),
                connection_id="conn_0000000000000000000000000",
                idempotency_key="moaref-test:connection-notice",
            )
        )
    assert refused.value.status == 404  # a connection that is not Moaref's in this org


async def test_a_fan_out_reaches_each_person_once(
    app: FastAPI, platform: Platform, people: Any, inbox: Inbox
) -> None:
    """One event to everyone holding a level (owner and recruiter): each person has a key of
    their own, so both are told, and a redelivered event tells nobody twice."""
    event = {
        "id": "evt_fanout_test",
        "tenantid": people.org("org_test"),
        "data": {
            "template": "moaref.stale_weekly",
            "recipient": {"kind": "role", "ref": "org:recruiter"},
            "channels": ["in_app"],
            "data": {"count": 3},
            "quiet_hours": False,
            "idempotency_key": f"stale_weekly:{people.org('org_test')}:fanout-test",
        },
    }
    for _ in range(2):  # Kafka delivers at least once
        async with system_session(app.state.sessionmaker) as session:
            assert await sender.send(session, platform, event) == 2
    assert len(inbox.notified("usr_admin", "moaref.stale_weekly")) == 1
    assert len(inbox.notified("usr_recruiter", "moaref.stale_weekly")) == 1
    assert not inbox.notified("usr_member", "moaref.stale_weekly")


async def test_the_conversation_links_a_chat_and_runs_a_quick_referral(
    app: FastAPI, client: AsyncClient, as_user: AsUser, people: Any, inbox: Inbox
) -> None:
    """The bot's conversation as the hook runs it for each delivered update, with the database
    and Core real. Needs a real bot token, not verified here: Core accepting a bot, so the
    ``BotConnection`` row Moaref keeps after Core's 201 is written directly."""
    program = await make_program(client, as_user)
    job = await make_job(client, as_user, program["id"])
    await join_member(app, client, as_user)
    org = people.org("org_test")
    async with tenant_session(app.state.sessionmaker, org) as session:
        session.add(
            BotConnection(
                id="conn_test_bot",
                tenant_id=org,
                provider="bale",
                bot_username="acme_referrals_bot",
                connected_by=people.uid("usr_admin"),
            )
        )
    as_user("usr_member")
    deep = (await client.post("/v1/me/channel-links", json={"channel": "bale"})).json()
    assert deep["deep_link"].startswith("https://ble.ir/acme_referrals_bot?start=")
    token = deep["deep_link"].split("start=")[1]

    async def say(chat_id: str = "555", tenant: str = org, **message: Any) -> dict[str, Any]:
        return await bot.handle(
            app.state.sessionmaker,
            app.state.platform,
            app.state.kv,
            app.state.counters,
            tenant_id=tenant,
            connection_id="conn_test_bot",
            message={"channel": "bale", "chat_id": chat_id, **message},
        )

    # a /start token of this organisation does not link a chat with another organisation's bot
    elsewhere = await say(tenant=people.org("org_other"), text=f"/start {token}")
    assert "معتبر نیست" in elsewhere["text"]
    assert "وصل" in (await say(text=f"/start {token}"))["text"]
    assert "معتبر نیست" in (await say(text=f"/start {token}"))["text"]
    jobs = await say(text="آگهی‌ها")
    assert job["title"] in jobs["text"]
    for row in messenger.core_buttons(jobs["buttons"]):
        for button in row:
            assert 1 <= len(button["callback_data"].encode()) <= 64
    await say(callback=f"refer:job:{job['id']}")
    await say(text="سینا محمدی")
    await say(contact={"phone": "+989123456789"})
    preview = await say(callback="refer:rel:friend")
    assert "0912***6789" in preview["text"]
    done = await say(callback="refer:send")
    assert "سینا م." in done["text"]
    async with system_session(app.state.sessionmaker) as session:
        assert (await session.scalars(select(Referral.status))).all() == ["pending_candidate"]
        member = await session.scalar(
            select(Member).where(Member.resana_user_id == people.uid("usr_member"))
        )
        assert member is not None
        assert member.channel_links["bale"] | {"linked_at": None} == {
            "chat_id": "555",
            "connection_id": "conn_test_bot",
            "linked_at": None,
        }
        assert (await session.scalars(select(ChannelLinkToken.used_at))).first() is not None
    stranger = await say(chat_id="999", text="آگهی‌ها")
    assert "وصل نیست" in stranger["text"]
    # the same chat id in another organisation is another conversation
    other = await say(tenant=people.org("org_other"), text="آگهی‌ها")
    assert "وصل نیست" in other["text"]
    # a notice to the member now goes through this bot, falling over to e-mail. Core does not know
    # this connection (no real bot token here) and refuses the bot part: the member still hears
    async with system_session(app.state.sessionmaker) as session:
        built = await sender.build(
            session,
            app.state.platform,
            org,
            {
                "template": "moaref.job_closed",
                "recipient": {"kind": "member", "ref": member.id},
                "channels": member_channels(member.channel_links),
            },
        )
        assert [(n.channels, n.connection_id, n.failover) for n in built] == [
            (["bale", "email", "in_app"], "conn_test_bot", True)
        ]
        assert built[0].recipient.chat_id == "555"
        event = {
            "id": "evt_bot_notice",
            "tenantid": org,
            "data": {
                "template": "moaref.job_closed",
                "recipient": {"kind": "member", "ref": member.id},
                "channels": member_channels(member.channel_links),
                "quiet_hours": False,
                "idempotency_key": f"bot-notice:{member.id}",
            },
        }
        assert await sender.send(session, app.state.platform, event) == 1
    assert len(inbox.notified("usr_member", "moaref.job_closed")) == 1
