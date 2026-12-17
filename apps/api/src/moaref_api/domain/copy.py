"""Ready-made texts, and the rules every AI draft must pass (product doc §7).

A draft may use only the facts it was written from: no number, amount or date that is not in them,
no link or contact detail, nothing about who a person is (age, gender, marital status, religion,
ethnicity, nationality, disability or looks) and nothing past the length limit. A draft that breaks
a rule is dropped; when none is left, the ready-made text below is the answer. All pure.
"""

import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Literal

from moaref_common.jalali import to_jalali
from moaref_common.persian import normalize_text, to_persian_digits

type Locale = Literal["fa", "en"]
type Tone = Literal["friendly", "professional", "short"]

SHARE_MAX = 200
ANNOUNCEMENT_MAX = 500

_NUMBER = re.compile(r"\d+(?:[.,٫٬]\d+)*")
_LINK = re.compile(
    r"https?://|www\.|\b[\w-]+\.(?:ir|com|org|net|ai|io|me|co)\b|@[\w.-]+\.\w+|\bt\.me/",
    re.IGNORECASE,
)
_WORD = re.compile(r"[\w‌]+")

# words about who someone is rather than what the job needs (doc §7 "rule list"), fa and en
BANNED = frozenset(
    {
        # fa
        "آقا",
        "آقایان",
        "خانم",
        "خانمها",
        "خانم‌ها",
        "بانوان",
        "مرد",
        "مردان",
        "زن",
        "زنان",
        "مجرد",
        "متاهل",
        "جوان",
        "جوانان",
        "سن",
        "سنی",
        "مذهب",
        "مذهبی",
        "دین",
        "دینی",
        "مسلمان",
        "ملیت",
        "قومیت",
        "معلول",
        "معلولیت",
        "ظاهر",
        "خوش‌تیپ",
        "خوش‌چهره",
        "خوش‌سیما",
        "خوش‌برخورد",
        "باردار",
        "بارداری",
        # en
        "male",
        "female",
        "man",
        "men",
        "woman",
        "women",
        "gentleman",
        "gentlemen",
        "lady",
        "ladies",
        "girl",
        "girls",
        "boy",
        "boys",
        "guy",
        "guys",
        "young",
        "youthful",
        "age",
        "aged",
        "married",
        "pregnant",
        "religion",
        "religious",
        "muslim",
        "christian",
        "jewish",
        "nationality",
        "ethnicity",
        "disabled",
        "disability",
        "handsome",
        "pretty",
        "attractive",
        "appearance",
        "native",
    }
)


def _key(text: str) -> str:
    return normalize_text(text).casefold()


def numbers(text: str) -> frozenset[str]:
    """Every number in a text, digits made Latin and thousands separators dropped."""
    found = _NUMBER.findall(normalize_text(text))
    return frozenset(n.replace(",", "").replace("٬", "").replace("٫", ".") for n in found)


def banned_terms(text: str) -> list[str]:
    return sorted({word for word in _WORD.findall(_key(text)) if word in BANNED})


def problems(
    text: str, *, facts: Iterable[str], limit: int, must_name: str | None = None
) -> list[str]:
    """Why a draft cannot be shown (empty when it can)."""
    found: list[str] = []
    if not text.strip():
        return ["empty"]
    if len(text) > limit:
        found.append("too_long")
    if _LINK.search(text):
        found.append("link_or_contact")
    if numbers(text) - numbers(" ".join(facts)):
        found.append("number_not_in_facts")
    if banned_terms(text):
        found.append("discriminatory_term")
    if must_name and _key(must_name) not in _key(text):
        found.append("job_title_missing")
    return found


def fit(text: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# --- ready-made texts --------------------------------------------------------------------------


def share_templates(
    *, title: str, company: str, city: str | None, remote: bool, locale: Locale
) -> list[tuple[Tone, str]]:
    """Three ready-made share messages (the link is added after the text)."""
    if locale == "en":
        where = f" in {city}" if city else (" (remote)" if remote else "")
        texts: list[tuple[Tone, str]] = [
            (
                "friendly",
                f"{company} is hiring: {title}{where}. If it fits you or someone you know, "
                "apply through my link.",
            ),
            (
                "professional",
                f"{company} has an opening for {title}{where}. Apply via my referral link.",
            ),
            ("short", f"{title} at {company} — apply through my link."),
        ]
    else:
        where = f" در {city}" if city else (" (دورکاری)" if remote else "")
        texts = [
            (
                "friendly",
                f"«{company}» برای «{title}»{where} نیرو می‌خواهد. اگر خودت یا کسی که "
                "می‌شناسی مناسبش است، از لینک من اقدام کن.",
            ),
            (
                "professional",
                f"فرصت شغلی «{title}»{where} در «{company}». "
                "برای درخواست با معرفی من از لینک زیر اقدام کنید.",
            ),
            ("short", f"«{title}» در «{company}» — از لینک من اقدام کن."),
        ]
    return [(tone, fit(text, SHARE_MAX)) for tone, text in texts]


def day_text(value: date, locale: Locale) -> str:
    if locale == "en":
        return f"{value.day} {value:%B %Y}"
    return to_persian_digits(to_jalali(value).format("fa"))


def reward_change(multiplier: Decimal | None, bonus_irr: int | None, locale: Locale) -> str:
    """How a campaign changes the reward, written as the announcement's facts say it."""
    if multiplier is not None:
        factor = f"{multiplier.normalize():f}"
        if locale == "en":
            return f"rewards multiplied by {factor}"
        return f"پاداش {to_persian_digits(factor).replace('.', '٫')} برابر"
    toman = (bonus_irr or 0) // 10
    if locale == "en":
        return f"an extra {toman:,} Toman per hire"
    return f"{to_persian_digits(f'{toman:,}').replace(',', '٬')} تومان پاداش اضافه برای هر استخدام"


def announcement_template(
    *, name: str, starts: str, ends: str, change: str, titles: list[str], locale: Locale
) -> str:
    shown = titles[:4]
    if locale == "en":
        jobs = ", ".join(shown) + (" and more" if len(titles) > len(shown) else "")
        text = (
            f"Referral campaign “{name}” runs from {starts} to {ends}: {change} for referrals "
            f"to {jobs}. Take your personal link from Jobs and share it with friends."
        )
    else:
        jobs = "، ".join(f"«{t}»" for t in shown) + (
            " و آگهی‌های دیگر" if len(titles) > len(shown) else ""
        )
        text = (
            f"کمپین معرفی «{name}» از {starts} تا {ends}: {change} برای معرفی به {jobs}. "
            "لینک شخصی‌ات را از بخش آگهی‌ها بردار و برای دوستانت بفرست."
        )
    return fit(text, ANNOUNCEMENT_MAX)
