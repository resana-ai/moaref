"""fa/en text for problem titles (RFC 9457). ``type`` and ``code`` are never translated."""

from collections.abc import Mapping

from fastapi import Request

TITLES: dict[str, dict[str, str]] = {
    "unauthenticated": {"fa": "ابتدا وارد شوید", "en": "Authentication required"},
    "invalid-token": {
        "fa": "نشست شما معتبر نیست یا منقضی شده است",
        "en": "Invalid or expired token",
    },
    "insufficient-scope": {"fa": "این دسترسی به برنامه داده نشده است", "en": "Missing scope"},
    "org-required": {"fa": "سازمان فعال مشخص نیست", "en": "Organization header required"},
    "forbidden": {"fa": "اجازه‌ی این کار را ندارید", "en": "Not allowed"},
    "human-only": {
        "fa": "این کار فقط با اقدام خود شما انجام می‌شود",
        "en": "Only a person can do this",
    },
    "not-found": {"fa": "پیدا نشد", "en": "Not found"},
    "validation-error": {"fa": "اطلاعات واردشده معتبر نیست", "en": "Invalid input"},
    "version-conflict": {"fa": "این مورد را کس دیگری تغییر داده است", "en": "Resource changed"},
    "precondition-required": {
        "fa": "نسخه‌ی مورد (If-Match) لازم است",
        "en": "If-Match header required",
    },
    "idempotency-key-reused": {
        "fa": "این کلید قبلاً با درخواست دیگری استفاده شده است",
        "en": "Idempotency-Key reused",
    },
    "job-receipt-updated": {
        "fa": "این فرصت شغلی تغییر کرده است. پیش از ثبت دوباره، فهرست فرصت‌ها را بررسی کنید.",
        "en": "The job changed. Review the jobs list before submitting again.",
    },
    "job-receipt-access-changed": {
        "fa": "دسترسی شما تغییر کرده است. فهرست فرصت‌ها را با دسترسی کنونی باز کنید.",
        "en": "Your access changed. Open the jobs list with your current permissions.",
    },
    "job-receipt-review": {
        "fa": "نتیجهٔ درخواست قبلی را در فهرست فرصت‌های شغلی بررسی کنید.",
        "en": "Check the jobs list for your earlier submission before creating a new job.",
    },
    "idempotency-in-progress": {
        "fa": "درخواست قبلی هنوز در حال انجام است",
        "en": "Request still in progress",
    },
    "plan-limit-reached": {"fa": "به سقف پلن رسیده‌اید", "en": "Plan limit reached"},
    "rate-limited": {
        "fa": "درخواست‌ها بیش از حد است؛ کمی بعد دوباره تلاش کنید",
        "en": "Too many requests",
    },
    "conflict": {"fa": "این کار با وضعیت فعلی ممکن نیست", "en": "Conflict with the current state"},
    "upstream-unavailable": {
        "fa": "سرویس رسانا موقتاً در دسترس نیست",
        "en": "Resana Core is unavailable",
    },
    "org-not-installed": {
        "fa": "معرف برای این سازمان نصب نیست؛ مدیر سازمان می‌تواند آن را در رسانا نصب کند",
        "en": "Moaref is not installed for this organisation; an owner or admin can install it",
    },
}


def register_titles(titles: Mapping[str, Mapping[str, str]]) -> None:
    """Products add their own problem slugs (e.g. ``duplicate-referral``) at import time."""
    for slug, by_lang in titles.items():
        TITLES[slug] = dict(by_lang)


def request_language(request: Request) -> str:
    header = request.headers.get("accept-language", "fa").lower()
    return "en" if header.startswith("en") else "fa"


def title_for(slug: str, language: str, fallback: str) -> str:
    return TITLES.get(slug, {}).get(language, fallback)
