"""Personal share links, click tracking without personal data, and signed webhooks.

- Codes are 8 base62 characters from a CSPRNG (218 trillion values; brute force is rate-limited).
- A click is counted once per visitor per day: ``visitor_hash`` is an HMAC of (IP, user agent)
  with a salt that changes every day, so no raw IP is stored and visitors cannot be followed
  across days. Link-preview bots and prefetches are never counted.
- Webhooks carry ``Resana-Signature: t=<unix>,v1=<hex HMAC-SHA256 of "t.body">``; receivers
  reject anything older than five minutes.
"""

import hashlib
import hmac
import re
import secrets
import string
import time

# click counting lives in moaref_common (moaref-share uses it too); re-exported for the API
from moaref_common.clicks import ip_hash as ip_hash
from moaref_common.clicks import is_preview as is_preview
from moaref_common.clicks import ua_class as ua_class
from moaref_common.clicks import visitor_hash as visitor_hash

ALPHABET = string.digits + string.ascii_letters
CODE_LENGTH = 8
CODE_PATTERN = re.compile(r"^[0-9A-Za-z]{8}$")


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def new_token(nbytes: int = 32) -> str:
    """Public bearer tokens (candidate invitation, status page, invites): only the hash is kept."""
    return secrets.token_urlsafe(nbytes)


SHARE_CHANNELS = (
    "bale",
    "telegram",
    "whatsapp",
    "linkedin",
    "instagram",
    "sms",
    "email",
    "copy",
    "qr",
    "story",
)


def share_text(*, job_title: str, company: str, url: str, locale: str = "fa") -> str:
    if locale == "en":
        return f"{company} is hiring: {job_title}. I can refer you — apply here: {url}"
    return (
        f"«{company}» برای «{job_title}» نیرو می‌خواهد. "
        f"از این لینک اقدام کن تا معرفی‌ات ثبت شود: {url}"
    )


# --- webhook signatures ------------------------------------------------------------------------

TOLERANCE_SECONDS = 300


def sign(secret: str, body: bytes, timestamp: int | None = None) -> str:
    ts = int(time.time()) if timestamp is None else timestamp
    digest = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def verify(secret: str, header: str | None, body: bytes, now: int | None = None) -> bool:
    if not header:
        return False
    parts = dict(item.split("=", 1) for item in header.split(",") if "=" in item)
    try:
        ts = int(parts.get("t", ""))
    except ValueError:
        return False
    current = int(time.time()) if now is None else now
    if abs(current - ts) > TOLERANCE_SECONDS:
        return False
    expected = sign(secret, body, ts).split("v1=", 1)[1]
    # as bytes: a header with non-ASCII characters in it is simply a wrong signature
    return hmac.compare_digest(expected.encode(), parts.get("v1", "").encode())
