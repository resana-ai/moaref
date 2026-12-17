"""Candidate contacts: normalisation, tenant-scoped keys and the blind index for name search.

Moaref never stores a candidate's mobile, email or name in clear text. What it keeps:

- ``mobile_key`` / ``email_key`` — HMAC of the normalised value with the tenant's key: exact,
  deterministic duplicate detection ("first referrer") without being able to read the value back.
- ``name_index`` — HMACs of the normalised name tokens: HR can search «سینا» or «محمدي» and find
  «سینا محمدی», but the index cannot be reversed or used across organisations.
- the encrypted record itself (``FieldCipher``), decrypted only for people allowed to see it.
"""

import hashlib
import hmac
import re
from dataclasses import dataclass

from moaref_common.crypto import contact_key, derive_key
from moaref_common.persian import normalize_text
from moaref_common.phone import is_iranian_mobile, normalize_phone

_EMAIL = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$")
_NAME_ALLOWED = re.compile(r"[^\w\s‌.\-']", re.UNICODE)
NAME_MIN, NAME_MAX = 2, 80


def normalize_mobile(raw: str) -> str | None:
    """E.164 (``+989123456789``); Persian/Arabic digits, 0/+98/0098, spaces and dashes accepted."""
    return normalize_phone(raw) if raw and raw.strip() else None


def normalize_email(raw: str | None) -> str | None:
    if not raw:
        return None
    value = normalize_text(raw).replace(" ", "").lower()
    return value if _EMAIL.match(value) else None


def normalize_name(raw: str) -> str:
    """Canonical Persian name: unified ی/ک, one ZWNJ, Latin digits, single spaces."""
    return normalize_text(_NAME_ALLOWED.sub(" ", raw or ""))


def valid_name(name: str) -> bool:
    return NAME_MIN <= len(name) <= NAME_MAX and any(ch.isalpha() for ch in name)


def display_name(name: str) -> str:
    """«سینا محمدی» → «سینا م.» — what a referrer or a list without permission may show."""
    parts = normalize_name(name).split(" ")
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} {parts[-1][0]}."


def initials(name: str) -> str:
    """«سینا محمدی» → «س. م.» — all an agent's approval card shows of a candidate: Core shows the
    card to the organisation's owners and admins too, who must not learn who was referred before
    the candidate confirms (ADR 0018)."""
    return " ".join(f"{word[0]}." for word in normalize_name(name).split() if word)


def mask_mobile(e164: str) -> str:
    """``+989123456789`` → ``0912***6789`` (the format of the product spec)."""
    local = "0" + e164[3:] if e164.startswith("+98") else e164
    return f"{local[:4]}***{local[-4:]}"


def sms_reachable(e164: str) -> bool:
    """SMS invitations go only to Iranian mobiles; other numbers are accepted but get email."""
    return is_iranian_mobile(e164)


def name_tokens(name: str) -> list[str]:
    """Search tokens of a name: normalised words of 2+ letters, ZWNJ parts included."""
    words = normalize_name(name).replace("‌", " ").split(" ")
    return sorted({w.lower() for w in words if len(w) >= 2})


def blind_token(secret: bytes, tenant_id: str, token: str) -> str:
    key = derive_key(secret, "name-index", tenant_id)
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()[:24]


def name_index(secret: bytes, tenant_id: str, name: str) -> list[str]:
    return [blind_token(secret, tenant_id, token) for token in name_tokens(name)]


def query_index(secret: bytes, tenant_id: str, query: str) -> list[str]:
    """Blind tokens for a search box value; every token must match (AND)."""
    return name_index(secret, tenant_id, query)


@dataclass(frozen=True, slots=True)
class ContactKeys:
    mobile: str | None
    email: str | None

    def values(self) -> list[str]:
        return [key for key in (self.mobile, self.email) if key]


def contact_keys(
    secret: bytes, tenant_id: str, mobile_e164: str | None, email: str | None
) -> ContactKeys:
    return ContactKeys(
        mobile=contact_key(secret, tenant_id, f"tel:{mobile_e164}") if mobile_e164 else None,
        email=contact_key(secret, tenant_id, f"mailto:{email}") if email else None,
    )


def similar_names(a: str, b: str, threshold: float = 0.6) -> bool:
    """Suggestion only (never an automatic merge): token overlap of two normalised names."""
    left, right = set(name_tokens(a)), set(name_tokens(b))
    if not left or not right:
        return False
    return len(left & right) / len(left | right) >= threshold
