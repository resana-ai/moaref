"""moaref-share on its own: Persian text and cards, the click buffer and production settings.
Redirects, previews, cards and clicks against the real API: apps/api/tests/integration/
test_share_app.py."""

import socket

import httpx
import pytest

from moaref_share.cards import Card, font, parse_hex, render, shape, wrap
from moaref_share.clicks import Clicks, MemoryBuffer
from moaref_share.main import valid_code
from moaref_share.settings import Settings

pytestmark = pytest.mark.anyio
CODE = "Ab3dE5fG"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_click_buffer_survives_an_api_outage() -> None:
    with socket.socket() as probe:  # a port nothing listens on: the API is down
        probe.bind(("127.0.0.1", 0))
        down = f"http://127.0.0.1:{probe.getsockname()[1]}"
    async with httpx.AsyncClient(base_url=down, timeout=2) as client:
        clicks = Clicks(MemoryBuffer(), client, batch=2)
        for n in range(3):
            await clicks.add({"link_id": "lnk_1", "kind": "click", "n": n})
        assert await clicks.flush() == 0
        assert await clicks.buffer.size() == 3


def test_persian_text_helpers() -> None:
    assert valid_code(CODE)
    assert not valid_code("short")
    assert parse_hex("#8B5CF6") == (139, 92, 246)
    assert parse_hex("violet") is None
    assert parse_hex("#GGGGGG") is None
    assert shape("۲ نفر") != "۲ نفر"  # reordered for display
    assert "۱۴۰۵" in shape("سال 1405")
    lines = wrap(
        "برنامه‌نویس ارشد اندروید با تجربه‌ی کار روی اپ‌های پرمخاطب فروشگاهی",
        font(84, bold=True),
        600,
        2,
    )
    assert len(lines) == 2
    assert lines[-1].endswith("…")
    data = render(Card("شرکت", "انباردار", None, None, None, "https://x.test/r/Ab3dE5fG"), "square")
    assert data.startswith(b"\x89PNG")


def test_production_needs_real_secrets() -> None:
    with pytest.raises(ValueError, match="redis_url"):
        Settings(env="prod", internal_token="t" * 40, secret_key="s" * 40)
    with pytest.raises(ValueError, match="secret_key"):
        Settings(env="prod", redis_url="redis://valkey:6379/1", internal_token="t" * 40)
    with pytest.raises(ValueError, match="internal_token"):
        Settings(env="prod", redis_url="redis://valkey:6379/1", secret_key="s" * 40)
    ok = Settings(
        env="prod", redis_url="redis://valkey:6379/1", internal_token="t" * 40, secret_key="s" * 40
    )
    assert ok.share_origin == "https://moaref.resana.ai"
