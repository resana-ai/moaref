"""Moaref's problem types (product doc §6 "error codes"), with fa/en titles.

All share the base ``https://moaref.resana.ai/problems/``; ``code`` is the slug with underscores.
"""

from moaref_api.i18n import register_titles

TITLES: dict[str, dict[str, str]] = {
    "terms-not-accepted": {
        "fa": "برای ادامه، قوانین فعلی برنامه را بپذیرید",
        "en": "Accept the current program terms to continue",
    },
    "member-inactive": {
        "fa": "عضویت شما در برنامه‌ی معرفی فعال نیست",
        "en": "Your membership is not active",
    },
    "job-not-referable": {
        "fa": "این موقعیت الان قابل معرفی نیست",
        "en": "This job cannot take referrals right now",
    },
    "relationship-required": {
        "fa": "رابطه‌ی خود با این فرد را مشخص کنید",
        "en": "Declare your relationship with this person",
    },
    "candidate-not-referable": {
        "fa": "این فرد را نمی‌توان معرفی کرد",
        "en": "This person cannot be referred",
    },
    "already-referred": {
        "fa": "این فرد قبلاً معرفی شده است؛ طبق قوانین اعتبار با اولین معرف است",
        "en": "Already referred; credit goes to the first referrer",
    },
    "daily-referral-limit": {
        "fa": "سقف معرفی مستقیم امروز شما پر شده است",
        "en": "Daily direct referral limit reached",
    },
    "service-not-connected": {
        "fa": "این سرویس هنوز وصل نشده است",
        "en": "This service is not connected yet",
    },
    "link-expired": {
        "fa": "این لینک دیگر فعال نیست",
        "en": "This link is no longer active",
    },
    "approver-conflict": {
        "fa": "تأییدکننده نمی‌تواند معرف یا تأییدکننده‌ی اشتغال همین پاداش باشد",
        "en": "The approver cannot be the referrer or the person who confirmed employment",
    },
    "requires-human": {
        "fa": "این کار فقط با اقدام یک انسان انجام می‌شود",
        "en": "Only a person can do this",
    },
    "panel-exclusion-required": {
        "fa": "ابتدا پرچم‌های تعارض را بررسی و کنار گذاشتن معرف از ارزیابی را ثبت کنید",
        "en": "Review the conflict flags and record the referrer's panel exclusion first",
    },
    "reward-not-eligible": {
        "fa": "این پاداش در این وضعیت قابل این کار نیست",
        "en": "The reward is not eligible for this",
    },
    "payroll-batch-locked": {
        "fa": "این دسته‌ی حقوق قفل است؛ ابتدا آن را بازگشایی کنید",
        "en": "The payroll batch is locked; reopen it first",
    },
    "ats-signature-invalid": {
        "fa": "امضای وب‌هوک معتبر نیست",
        "en": "Invalid webhook signature",
    },
    "suggestions-changed": {
        "fa": "پیشنهادهای انتخاب‌شده تغییر کرده‌اند. فهرست را تازه کنید و دوباره بررسی کنید.",
        "en": "The selected suggestions changed. Refresh the list and review them again.",
    },
    "invalid-transition": {
        "fa": "این تغییر وضعیت ممکن نیست",
        "en": "This status change is not allowed",
    },
    "reason-required": {"fa": "دلیل را بنویسید", "en": "A reason is required"},
    "program-not-active": {
        "fa": "برنامه فعال نیست",
        "en": "The program is not active",
    },
    "terms-required": {
        "fa": "پیش از فعال‌سازی، متن قوانین را منتشر کنید",
        "en": "Publish the program terms before activating it",
    },
    "rule-in-use": {
        "fa": "این قاعده پاداش ثبت‌شده دارد و حذف نمی‌شود",
        "en": "The rule has rewards and cannot be deleted",
    },
    "open-jobs": {
        "fa": "برنامه آگهی باز دارد",
        "en": "The program still has open jobs",
    },
    "appeal-not-allowed": {
        "fa": "برای این تصمیم اعتراض ممکن نیست",
        "en": "This decision cannot be appealed",
    },
    "otp-invalid": {"fa": "کد تأیید درست نیست", "en": "Invalid verification code"},
    "file-required": {"fa": "فایل را بارگذاری کنید", "en": "Upload the file first"},
    "invalid-file": {"fa": "فایل قابل خواندن نیست", "en": "The file cannot be read"},
    "undo-expired": {
        "fa": "مهلت بازگردانی گذشته یا معرف خبردار شده است",
        "en": "The undo window has passed",
    },
}

TITLES["invalid-cursor"] = {"fa": "نشانگر صفحه معتبر نیست", "en": "Invalid cursor"}
TITLES["bot-token-invalid"] = {
    "fa": "پیام‌رسان توکن این بات را نپذیرفت",
    "en": "The messenger refused the bot token",
}
TITLES["bot-in-use"] = {
    "fa": "پیام‌های این بات به اتصال دیگری می‌رود",
    "en": "Another connection already takes this bot's updates",
}
TITLES["bot-not-connected"] = {
    "fa": "سازمان شما هنوز این بات را وصل نکرده است",
    "en": "Your organisation has not connected this bot",
}


def register() -> None:
    """Called when the app starts (and at import), so titles exist before the first request."""
    register_titles(TITLES)


register()
