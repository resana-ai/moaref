"""Rewards an assistant sets: whole toman in, Rials kept, words back."""

import pytest
from pydantic import TypeAdapter

from moaref_api.domain import money

READ = TypeAdapter[int](money.Toman)


@pytest.mark.parametrize("text", ["۵۰۰۰۰۰۰", "5,000,000", "٥٠٠٠٠٠٠", 5_000_000])
def test_persian_digits_and_separators_are_read(text: str | int) -> None:
    assert READ.validate_python(text) == 5_000_000


def test_a_reward_is_said_the_way_people_say_it() -> None:
    assert money.amount_in_words(5_000_000, "reward") == {
        "fa": "۵ میلیون تومان برای هر استخدام",
        "en": "5 million toman for each hire",
    }
    assert money.amount_in_words(0)["fa"] == "۰ تومان"


def test_a_lost_million_is_named_in_the_refusal() -> None:
    with pytest.raises(money.ImplausiblePayError, match="for 5 million toman send 5000000"):
        money.ensure_plausible(5, "reward", money.LIMITS)


def test_rials_sent_as_toman_are_named_in_the_refusal() -> None:
    with pytest.raises(money.ImplausiblePayError, match="it is 25 million toman: send 25000000"):
        money.ensure_plausible(250_000_000, "reward", money.LIMITS)


def test_a_likely_reward_and_no_reward_pass() -> None:
    money.ensure_plausible(25_000_000, "reward", money.LIMITS)
    money.ensure_plausible(None, "reward", money.LIMITS)


def test_conflicting_bonus_units_are_rejected() -> None:
    assert money.bonus_rials(5_000_000, None) == 50_000_000
    assert money.bonus_rials(None, 50_000_000) == 50_000_000
    with pytest.raises(money.ImplausiblePayError):
        money.bonus_rials(5_000_000, 60_000_000)
