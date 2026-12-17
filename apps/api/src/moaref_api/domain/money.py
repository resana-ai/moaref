"""Amounts the way people say them: whole toman, in words, with limits that catch a lost «million».

Moaref stores integer Rials. An assistant sends toman, so an amount that is a million times too
small or ten times too big is refused here, before anybody is told about it.
"""

import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BeforeValidator, Field

from moaref_common.persian import to_persian_digits

type Limits = Mapping[str, tuple[int, int]]
type PayWarning = Literal["too_low", "too_high"]

RIALS = 10
# least and most an assistant may send, in toman (``MOAREF_REWARD_LIMITS_TOMAN`` changes them)
LIMITS: dict[str, tuple[int, int]] = {"reward": (50_000, 200_000_000)}
PERIODS = {"reward": ("برای هر استخدام", "for each hire")}
SCALES = (  # size, smallest step that still reads well, Persian, English
    (10**9, 10**7, "میلیارد", "billion"),
    (10**6, 10**4, "میلیون", "million"),
    (10**3, 10**3, "هزار", "thousand"),
)
LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789", ",،٬ _")


class ImplausiblePayError(ValueError):
    """The message says what to send instead."""


def whole(value: Any) -> Any:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ImplausiblePayError("Send a whole number of toman")
    if isinstance(value, int):
        return value
    text = value.strip()
    if not re.fullmatch(r"\d+|\d{1,3}([,،٬ _])\d{3}(?:\1\d{3})*", text):
        raise ValueError("Use whole toman with groups of three digits, for example 25,000,000")
    return text.translate(LATIN)


Toman = Annotated[int, BeforeValidator(whole), Field(ge=0, le=10**12)]


def bonus_rials(toman: int | None, rials: int | None) -> int | None:
    if toman is not None and rials is not None:
        raise ImplausiblePayError("Send only bonus_toman for the reward")
    return rials if toman is None else toman * RIALS


def _parts(amount: int) -> tuple[str, str, str]:
    for size, step, persian, english in SCALES:
        if amount >= size and amount % step == 0:
            return f"{Decimal(amount) / size:f}", persian, english
    return f"{amount:,}", "", ""


def _fa(number: str) -> str:
    return to_persian_digits(number.replace(",", "٬").replace(".", "٫"))


def _join(*words: str) -> str:
    return " ".join(w for w in words if w)


def in_words(low: int | None, high: int | None, kind: str = "") -> dict[str, str]:
    """``5_000_000, 5_000_000, "reward"`` → ``۵ میلیون تومان برای هر استخدام``."""
    period_fa, period_en = PERIODS.get(kind, ("", ""))
    if low is None and high is None:
        return {"fa": "", "en": ""}
    if low is not None and high is not None and low != high:
        a, a_fa, a_en = _parts(low)
        b, b_fa, b_en = _parts(high)
        same = a_fa == b_fa
        return {
            "fa": _join(_fa(a), "" if same else a_fa, "تا", _fa(b), b_fa, "تومان", period_fa),
            "en": _join(a, "" if same else a_en, "to", b, b_en, "toman", period_en),
        }
    number, persian, english = _parts(low if low is not None else high or 0)
    before_fa, before_en = ("", "") if low == high else ("از", "from")
    if low is None:
        before_fa, before_en = "تا", "up to"
    return {
        "fa": _join(before_fa, _fa(number), persian, "تومان", period_fa),
        "en": _join(before_en, number, english, "toman", period_en),
    }


def amount_in_words(amount: int, kind: str = "") -> dict[str, str]:
    return in_words(amount, amount, kind)


def warning(amount: int | None, kind: str, limits: Limits) -> PayWarning | None:
    if amount is None or kind not in limits:
        return None
    least, most = limits[kind]
    if amount < least:
        return "too_low"
    return "too_high" if amount > most else None


def _meant(amount: int, kind: str, limits: Limits) -> int | None:
    """What the caller probably meant: the million or thousand left out, or Rials."""
    if warning(amount, kind, limits) == "too_high":
        tries = [amount // RIALS]
    else:
        tries = [amount * 10**6, amount * 10**3]
    return next((t for t in tries if warning(t, kind, limits) is None), None)


def ensure_plausible(amount: int | None, kind: str, limits: Limits) -> None:
    found = warning(amount, kind, limits)
    if amount is None or found is None:
        return
    period = PERIODS[kind][1]
    least, most = (amount_in_words(v)["en"] for v in limits[kind])
    if found == "too_low":
        text = f"{amount} toman {period} is not possible"
        guess = "for {words} send {value}"
    else:
        text = f"{amount} toman {period} is more than Moaref takes from an assistant"
        guess = "if this was in rials, it is {words}: send {value}"
    meant = _meant(amount, kind, limits)
    if meant is not None:
        text += "; " + guess.format(words=amount_in_words(meant)["en"], value=meant)
    text += f". Expected: {least} to {most} {period}."
    if found == "too_high":
        text += " If a person really means more, they enter it on the page."
    raise ImplausiblePayError(text)
