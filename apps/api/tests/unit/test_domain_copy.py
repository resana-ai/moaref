"""The rules every AI draft passes before anyone sees it, and the ready-made texts (pure)."""

from datetime import date
from decimal import Decimal

import pytest

from moaref_api.ai import reason_for
from moaref_api.ai.prompts import CAMPAIGN_ANNOUNCEMENT, PROMPTS, SHARE_MESSAGE
from moaref_api.domain import copy

FACTS = ["کارشناس فروش سازمانی", "فروشگاه اینترنتی نمونه", "تهران", "۱۸ آذر ۱۴۰۵"]


def test_a_draft_that_keeps_to_the_facts_passes() -> None:
    text = "«فروشگاه اینترنتی نمونه» در تهران کارشناس فروش سازمانی می‌خواهد؛ از لینک من اقدام کن."
    assert copy.problems(text, facts=FACTS, limit=200, must_name="کارشناس فروش سازمانی") == []


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("کارشناس فروش سازمانی با حقوق ۳۰ میلیون", "number_not_in_facts"),
        ("کارشناس فروش سازمانی with salary 30,000,000", "number_not_in_facts"),
        ("کارشناس فروش سازمانی — زنگ بزن 09121234567", "number_not_in_facts"),
        ("کارشناس فروش سازمانی: https://example.com/apply", "link_or_contact"),
        ("کارشناس فروش سازمانی: jobs@example.com", "link_or_contact"),
        ("کارشناس فروش سازمانی، ترجیحاً آقا و مجرد", "discriminatory_term"),
        ("We need a young کارشناس فروش سازمانی", "discriminatory_term"),
        ("یک فرصت شغلی عالی در تهران", "job_title_missing"),
        ("کارشناس فروش سازمانی " + "خیلی " * 60, "too_long"),
        ("   ", "empty"),
    ],
)
def test_drafts_that_break_a_rule_are_named(text: str, problem: str) -> None:
    assert problem in copy.problems(text, facts=FACTS, limit=200, must_name="کارشناس فروش سازمانی")


def test_numbers_match_whatever_digits_and_separators_are_used() -> None:
    assert copy.numbers("۱۸ آذر ۱۴۰۵ و ۵٬۰۰۰٬۰۰۰ تومان و ۱٫۵ برابر") == {
        "18",
        "1405",
        "5000000",
        "1.5",
    }
    assert copy.numbers("18 Azar 1405, 5,000,000 Toman, 1.5x") == {"18", "1405", "5000000", "1.5"}
    draft = "از ۱۸ آذر ۱۴۰۵: 5,000,000 تومان"
    assert copy.problems(draft, facts=["18 آذر 1405", "۵٬۰۰۰٬۰۰۰ تومان"], limit=200) == []


def test_banned_words_are_whole_words_in_either_script() -> None:
    assert copy.banned_terms("زنگ بزن؛ مردمی‌ترین تیم") == []  # «زن» and «مرد» inside other words
    assert copy.banned_terms("خانم‌ها و آقایان") == ["آقایان", "خانم‌ها"]
    assert copy.banned_terms("Women and MEN") == ["men", "women"]


def test_ready_made_share_texts_fit_and_name_the_job() -> None:
    for locale in ("fa", "en"):
        options = copy.share_templates(
            title="کارشناس فروش سازمانی",
            company="فروشگاه اینترنتی نمونه",
            city="تهران",
            remote=False,
            locale=locale,
        )
        assert [tone for tone, _ in options] == ["friendly", "professional", "short"]
        for _, text in options:
            assert len(text) <= copy.SHARE_MAX
            assert "کارشناس فروش سازمانی" in text
    long = copy.share_templates(
        title="ت" * 120, company="ش" * 200, city=None, remote=True, locale="fa"
    )
    assert all(len(text) <= copy.SHARE_MAX and text.endswith("…") for _, text in long[:2])


def test_campaign_facts_in_each_language() -> None:
    assert copy.day_text(date(2026, 12, 9), "fa") == "۱۸ آذر ۱۴۰۵"
    assert copy.day_text(date(2026, 12, 9), "en") == "9 December 2026"
    assert copy.reward_change(Decimal("1.50"), None, "fa") == "پاداش ۱٫۵ برابر"
    assert copy.reward_change(Decimal("2.00"), None, "en") == "rewards multiplied by 2"
    assert copy.reward_change(None, 50_000_000, "fa") == (
        "۵٬۰۰۰٬۰۰۰ تومان پاداش اضافه برای هر استخدام"
    )
    assert copy.reward_change(None, 50_000_000, "en") == "an extra 5,000,000 Toman per hire"


def test_the_ready_made_announcement_keeps_to_its_facts() -> None:
    titles = ["کارشناس فروش سازمانی", "برنامه‌نویس بک‌اند", "انباردار", "پشتیبان", "طراح"]
    facts = dict(name="جشنواره‌ی پاییز", starts="۱ آذر ۱۴۰۵", ends="۳۰ آذر ۱۴۰۵")
    change = copy.reward_change(Decimal("1.5"), None, "fa")
    text = copy.announcement_template(**facts, change=change, titles=titles, locale="fa")
    assert len(text) <= copy.ANNOUNCEMENT_MAX
    assert "و آگهی‌های دیگر" in text
    assert "«طراح»" not in text
    assert copy.problems(text, facts=[*facts.values(), change, *titles], limit=500) == []


def test_prompts_register_with_their_output_schema() -> None:
    assert [p.id for p in PROMPTS] == [
        "prompts/moaref/share_message",
        "prompts/moaref/campaign_announcement",
    ]
    spec = SHARE_MESSAGE.spec()
    assert spec["output_schema"]["required"] == ["options"]
    assert spec["params"] == {"route": "fast", "temperature": 0.6, "max_tokens": 600}
    assert "{{ input.title }}" in spec["user"]
    assert "{{ language }}" in spec["system"]
    assert "{% for job in input.jobs %}" in CAMPAIGN_ANNOUNCEMENT.spec()["user"]


def test_core_problem_codes_say_why_a_draft_is_ready_made() -> None:
    assert reason_for("CORE_AI_BUDGET_EXCEEDED") == "budget"
    assert reason_for("CORE_AI_INVALID_OUTPUT") == "invalid_output"
    assert reason_for("CORE_AI_UNAVAILABLE") == "unavailable"
    assert reason_for(None) == "unavailable"  # Core not reached, or the call timed out
