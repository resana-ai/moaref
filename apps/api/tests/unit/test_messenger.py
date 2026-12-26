"""Pure parts of the bot hook and of notification fan-out: what an update says, the buttons Core
takes, a delivery's claims against its body, and one idempotency key per recipient."""

import hashlib
import json
from typing import Any

import pytest

from moaref_api.errors import Problem
from moaref_api.platform.models import Notification, Recipient
from moaref_api.security import HOOK_TOKEN_TYPE, is_hook_token
from moaref_api.services import bot, messenger
from moaref_api.services.sender import message_key

PRIVATE = {"id": 5550001, "type": "private", "first_name": "رضا"}


def test_a_private_message_text_contact_or_press_is_said() -> None:
    text = {"update_id": 1, "message": {"message_id": 3, "chat": PRIVATE, "text": "آگهی‌ها"}}
    assert messenger.said(text) == messenger.Said(chat_id="5550001", text="آگهی‌ها")
    card = {
        "update_id": 2,
        "message": {
            "message_id": 4,
            "chat": PRIVATE,
            "contact": {"phone_number": "+989123456789", "first_name": "سینا"},
        },
    }
    assert messenger.said(card) == messenger.Said(chat_id="5550001", contact="+989123456789")
    press = {
        "update_id": 3,
        "callback_query": {
            "id": "4382",
            "from": {"id": 5550001},
            "message": {"message_id": 5, "chat": PRIVATE},
            "data": "jobs:0",
        },
    }
    assert messenger.said(press) == messenger.Said(
        chat_id="5550001", callback="jobs:0", callback_query_id="4382"
    )


@pytest.mark.parametrize(
    "update",
    [
        {"update_id": 4, "message": {"chat": {"id": -100, "type": "group"}, "text": "/jobs"}},
        {"update_id": 5, "channel_post": {"chat": {"id": -200, "type": "channel"}}},
        {"update_id": 6, "edited_message": {"chat": PRIVATE, "text": "x"}},
        {"update_id": 7, "message": {"chat": {"type": "private"}, "text": "no id"}},
        {"update_id": 8, "callback_query": {"id": "", "message": {"chat": PRIVATE}}},
        {"update_id": 9, "my_chat_member": {"chat": PRIVATE}},
    ],
)
def test_anything_else_is_not_a_conversation(update: dict[str, Any]) -> None:
    assert messenger.said(update) is None


def test_buttons_become_cores_inline_keyboard_within_telegrams_limits() -> None:
    keyboard = messenger.core_buttons(bot.MENU)
    assert keyboard[0][0] == {"text": "آگهی‌ها", "callback_data": "jobs:0"}
    job = "job_01KCQ3ZB8W2Y4T6V8X0Z2B4D6F"  # Moaref's ids: prefix and 26 characters
    for data in (f"refer:job:{job}", f"link:{job}", "refer:rel:former_colleague", "links:95"):
        assert len(data.encode()) <= 64
    long = messenger.core_buttons([[{"text": "ب" * 80, "data": "x"}]])
    assert len(long[0][0]["text"]) == 64


def _signed(body: bytes, **claims: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    delivery = json.loads(body)
    base = {
        "sub": "resana-core",
        "token_type": "messenger_update",
        "purpose": "messenger.update",
        "type": delivery["type"],
        "org_id": delivery["org_id"],
        "delivery_id": delivery["id"],
        "body_sha256": hashlib.sha256(body).hexdigest(),
    }
    if delivery["type"] == "update":
        base |= {"connection_id": delivery["connection_id"], "update_id": delivery["update_id"]}
    return {"typ": HOOK_TOKEN_TYPE, "alg": "ES256"}, base | claims


UPDATE = json.dumps(
    {
        "type": "update",
        "id": "mupd_1",
        "connection_id": "conn_1",
        "org_id": "org_1",
        "provider": "telegram",
        "update_id": 41,
        "update": {"update_id": 41, "message": {"chat": PRIVATE, "text": "/start"}},
    },
    ensure_ascii=False,
    separators=(",", ":"),
).encode()
PING = b'{"type":"ping","id":"mupd_2","org_id":"org_1","product":"moaref"}'


def test_a_delivery_passes_when_its_claims_and_body_agree() -> None:
    assert messenger.check_delivery(*_signed(UPDATE), UPDATE)["update_id"] == 41
    assert messenger.check_delivery(*_signed(PING), PING)["type"] == "ping"


@pytest.mark.parametrize(
    ("body", "change"),
    [
        (UPDATE, {"sub": "someone"}),
        (UPDATE, {"token_type": "access"}),
        (UPDATE, {"purpose": "login"}),
        (UPDATE, {"body_sha256": hashlib.sha256(b"{}").hexdigest()}),
        (UPDATE, {"org_id": "org_2"}),
        (UPDATE, {"connection_id": "conn_2"}),
        (UPDATE, {"update_id": 42}),
        (UPDATE, {"delivery_id": "mupd_9"}),
        (UPDATE, {"type": "ping"}),
        (PING, {"type": "update"}),
    ],
)
def test_a_delivery_is_refused_when_anything_disagrees(body: bytes, change: dict[str, Any]) -> None:
    header, claims = _signed(body, **change)
    with pytest.raises(Problem) as refused:
        messenger.check_delivery(header, claims, body)
    assert refused.value.status == 401


def test_a_delivery_needs_the_hook_token_type_and_its_exact_body() -> None:
    header, claims = _signed(UPDATE)
    with pytest.raises(Problem):
        messenger.check_delivery({"typ": "JWT"}, claims, UPDATE)
    with pytest.raises(Problem):
        messenger.check_delivery(header, claims, UPDATE + b"\n")
    claims.pop("connection_id")  # an update's token names its connection
    with pytest.raises(Problem):
        messenger.check_delivery(header, claims, UPDATE)


def test_a_hook_token_is_known_by_its_type_or_its_claims() -> None:
    assert is_hook_token({"typ": "resana-hook+JWT"})
    assert is_hook_token({"typ": "JWT"}, {"token_type": "messenger_update"})
    assert not is_hook_token({"typ": "at+jwt"}, {"token_type": "access"})


def _note(recipient: Recipient, channels: list[str] | None = None) -> Notification:
    return Notification(
        recipient=recipient,
        template="moaref.stale_weekly",
        channels=channels or ["in_app"],
    )


def test_each_recipient_of_a_fan_out_has_a_key_of_its_own() -> None:
    a, b = _note(Recipient(user_id="usr_a")), _note(Recipient(user_id="usr_b"))
    assert message_key("evt", a) != message_key("evt", b)
    # the same person keeps the same key, wherever they sort on a redelivery
    assert message_key("evt", a) == message_key("evt", _note(Recipient(user_id="usr_a")))
    assert message_key("evt", a) != message_key("evt", _note(Recipient(user_id="usr_a"), ["email"]))
    assert message_key("evt", a) == "evt:usr_a:in_app"


def test_a_contact_is_hashed_in_the_key() -> None:
    sms = _note(Recipient(phone="+989123456789"), ["sms"])
    mail = _note(Recipient(email="sina@example.org"), ["email"])
    keys = message_key("evt", sms), message_key("evt", mail)
    assert keys[0] != keys[1]
    assert all("989123456789" not in k and "example.org" not in k for k in keys)
    long = message_key("x" * 190, _note(Recipient(user_id="usr_" + "a" * 30)))
    assert len(long) <= 200
    assert long.startswith("h:")
