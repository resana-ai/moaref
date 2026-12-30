from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from resana_core.i18n import Translator
from resana_core.runtime import Runtime
from resana_core.web.core import Visitor, lang_url


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("client_locale", "chosen", "expected"),
    [("fa", "", "fa"), ("fa", "en", "en"), ("en", "fa", "fa")],
)
async def test_registered_product_language_follows_signin_and_signup(
    client_locale: str, chosen: str, expected: str
) -> None:
    redirect_uri = "https://referrals.example.test/auth/callback"
    client = SimpleNamespace(disabled_at=None, redirect_uris=[redirect_uri])
    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = client
    next_url = "/oauth/authorize?" + urlencode(
        {"client_id": "moaref", "redirect_uri": redirect_uri, "ui_locales": client_locale}
    )
    params = {"next": next_url, "lang": chosen}
    for route in ("/signin", "/signup"):
        scope: dict[str, Any] = {
            "type": "http",
            "method": "GET",
            "headers": [],
            "path": route,
            "query_string": urlencode(params).encode(),
        }
        request = Request(scope)
        view = Visitor(
            request, Mock(spec=Runtime), session, Translator("en"), "", False, None, None
        )
        await view.allow_return_to_client(next_url)
        assert view.t.locale == expected
        changed = "en" if expected == "fa" else "fa"
        switch = parse_qs(urlsplit(lang_url(request, changed)).query)
        nested = parse_qs(urlsplit(switch["next"][0]).query)
        assert nested["ui_locales"] == [changed]
        assert nested["redirect_uri"] == [redirect_uri]
        assert nested["client_id"] == ["moaref"]
