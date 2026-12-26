"""Contacts: normalisation, the duplicate key (2,000-pair acceptance set), blind name search."""

import random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moaref_api.domain import contacts
from moaref_api.domain.search import matcher, matches, skeleton
from moaref_common.persian import search_key, to_persian_digits

SECRET = b"unit-test-secret-unit-test-secret-0000"
TENANT = "org_test"
ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def _variants(local: str) -> list[str]:
    """How people type the same Iranian mobile ``09xxxxxxxxx``."""
    national = local[1:]
    return [
        local,
        f"+98{national}",
        f"0098{national}",
        f"98{national}",
        national,
        f"{local[:4]} {local[4:7]} {local[7:]}",
        f"{local[:4]}-{local[4:7]}-{local[7:]}",
        f"+98 ({national[:3]}) {national[3:6]} {national[6:]}",
        to_persian_digits(local),
        local.translate(ARABIC_DIGITS),
        f"+98 0{national}",
        f"‎{local}‏",
    ]


def _key(raw: str) -> str | None:
    mobile = contacts.normalize_mobile(raw)
    return contacts.contact_keys(SECRET, TENANT, mobile, None).mobile


def _pairs(count: int) -> list[tuple[str, str, bool]]:
    """Half the pairs are the same number typed differently, half are different numbers."""
    rng = random.Random(1405)  # noqa: S311 — reproducible test data, not secrets
    pairs: list[tuple[str, str, bool]] = []
    while len(pairs) < count:
        number = "09" + "".join(rng.choice("0123456789") for _ in range(9))
        forms = _variants(number)
        if len(pairs) % 2 == 0:
            pairs.append((rng.choice(forms), rng.choice(forms), True))
        else:
            other = list(number)
            position = rng.randrange(2, 11)
            other[position] = str((int(other[position]) + rng.randrange(1, 10)) % 10)
            pairs.append((rng.choice(forms), rng.choice(_variants("".join(other))), False))
    return pairs


def test_duplicate_key_is_exact_on_2000_pairs() -> None:
    pairs = _pairs(2000)
    wrong = [(a, b, same) for a, b, same in pairs if (_key(a) == _key(b)) != same]
    assert not wrong, wrong[:5]
    assert all(_key(a) is not None for a, _, _ in pairs)


def test_keys_are_tenant_scoped_and_irreversible() -> None:
    mobile = contacts.normalize_mobile("09123456789")
    here = contacts.contact_keys(SECRET, "org_a", mobile, "Sina@Example.COM ")
    there = contacts.contact_keys(SECRET, "org_b", mobile, "sina@example.com")
    assert here.mobile != there.mobile
    assert "9123456789" not in (here.mobile or "")
    assert contacts.normalize_email(" Sina@Example.COM ") == "sina@example.com"
    assert contacts.normalize_email("not-an-email") is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("۰۹۱۲ ۳۴۵ ۶۷۸۹", "+989123456789"),
        ("+98 912 345 6789", "+989123456789"),
        ("00989123456789", "+989123456789"),
        ("12345", None),
        ("+4915112345678", "+4915112345678"),
    ],
)
def test_mobile_normalisation(raw: str, expected: str | None) -> None:
    assert contacts.normalize_mobile(raw) == expected


def test_only_iranian_mobiles_get_sms() -> None:
    assert contacts.sms_reachable("+989123456789")
    assert not contacts.sms_reachable("+4915112345678")


def test_display_and_masking() -> None:
    assert contacts.display_name("سینا محمدی") == "سینا م."
    assert contacts.display_name("سینا") == "سینا"
    assert contacts.initials("سینا  محمدی") == "س. م."
    assert contacts.initials("Sina") == "S."
    assert contacts.mask_mobile("+989123456789") == "0912***6789"
    assert contacts.valid_name("سینا")
    assert not contacts.valid_name("۱")


@pytest.mark.parametrize(
    "query",
    ["محمدی", "محمدي", "سينا", "سینا محمدی", "۱۲", "١٢"],
)
def test_blind_name_search_forgives_letter_variants(query: str) -> None:
    index = contacts.name_index(SECRET, TENANT, "سینا محمدی ۱۲")
    tokens = contacts.query_index(SECRET, TENANT, query)
    assert tokens
    assert set(tokens) <= set(index)


def test_blind_index_does_not_match_other_names_or_tenants() -> None:
    index = contacts.name_index(SECRET, TENANT, "سینا محمدی")
    assert not set(contacts.query_index(SECRET, TENANT, "ندا")) <= set(index)
    assert not set(contacts.name_index(SECRET, "org_b", "سینا")) & set(index)


def test_similar_names_are_only_suggested() -> None:
    assert contacts.similar_names("سینا محمدی", "محمدی سینا")
    assert not contacts.similar_names("سینا محمدی", "ندا حسینی")
    assert not contacts.similar_names("", "سینا")


@pytest.mark.parametrize(
    ("query", "text", "found"),
    [
        ("barnamenevis", "برنامه‌نویس اندروید", True),
        ("android", "برنامه‌نویس اندروید", True),
        ("برنامه نویس", "برنامه‌نویس اندروید", True),
        ("tehran", "انباردار — تهران", True),
        ("مشهد", "انباردار — تهران", False),
        ("كارشناس", "کارشناس فروش", True),
    ],
)
def test_finglish_and_persian_search(query: str, text: str, found: bool) -> None:
    assert matches(query, text) is found


@given(
    st.text(alphabet="آبپتسجچخدرزژشعفقکگلمنوهی یک‌ۀك٪٠۴7asdgnwe, _", max_size=60),
    st.lists(st.text(max_size=110), max_size=10),
)
def test_compiled_search_preserves_each_terms_literal_and_finglish_match(
    query: str, texts: list[str]
) -> None:
    check = matcher(query)
    for text in [query, *texts]:
        folded = search_key(text)
        bones = skeleton(text).replace(" ", "")
        expected = True
        for word in search_key(query).split():
            if word not in folded:
                shape = skeleton(word).replace(" ", "")
                if len(shape) < 2 or shape not in bones:
                    expected = False
                    break
        assert check(text) is expected


@given(st.text(alphabet="ابپتسجچخدرزژشعفقکگلمنوهی ", min_size=1, max_size=20))
def test_skeleton_is_stable(text: str) -> None:
    assert skeleton(text) == skeleton(text.replace("ی", "ي").replace("ک", "ك"))
