"""Counting clicks on share links without personal data (used by moaref-api and moaref-share).

A click counts once per visitor per day: ``visitor_hash`` is an HMAC of (IP, user agent) with a
salt that changes every day, so no raw IP is stored and nobody can be followed across days.
Link-preview bots (Bale, Telegram, WhatsApp …), crawlers and browser prefetches never count.
"""

import hashlib
import hmac
import re
from datetime import date

from moaref_common.crypto import derive_key

_PREVIEW_BOTS = re.compile(
    r"TelegramBot|WhatsApp|facebookexternalhit|Facebot|Twitterbot|Slackbot|LinkedInBot|Discordbot|"
    r"SkypeUriPreview|Googlebot|bingbot|Applebot|redditbot|Pinterest|vkShare|Embedly|Iframely|"
    r"BaleBot|Bale\b|Eitaa|Rubika|Soroush|Igap|preview|crawler|spider|curl|wget|python-requests|"
    r"HeadlessChrome",
    re.IGNORECASE,
)
_MOBILE = re.compile(r"Mobile|Android|iPhone|iPad", re.IGNORECASE)


def is_preview(
    user_agent: str | None, headers: dict[str, str] | None = None, method: str = "GET"
) -> bool:
    """Link previews, crawlers and browser prefetches must not count as clicks."""
    if method.upper() == "HEAD":
        return True
    lowered = {k.lower(): v.lower() for k, v in (headers or {}).items()}
    if "prefetch" in lowered.get("purpose", "") or "prefetch" in lowered.get("sec-purpose", ""):
        return True
    if lowered.get("x-moz") == "prefetch":
        return True
    return not user_agent or bool(_PREVIEW_BOTS.search(user_agent))


def ua_class(user_agent: str | None) -> str:
    if not user_agent or _PREVIEW_BOTS.search(user_agent):
        return "bot"
    return "mobile" if _MOBILE.search(user_agent) else "desktop"


def visitor_hash(secret: bytes, ip: str, user_agent: str | None, day: date) -> str:
    key = derive_key(secret, "visitor", day.isoformat())
    return hmac.new(key, f"{ip}|{user_agent or ''}".encode(), hashlib.sha256).hexdigest()[:32]


def ip_hash(secret: bytes, ip: str, day: date) -> str:
    """Rate-limit key for an IP that is never stored in clear."""
    return visitor_hash(secret, ip, "rate", day)
