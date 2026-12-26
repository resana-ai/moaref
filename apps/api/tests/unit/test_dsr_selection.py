"""Data-subject requests must be answerable and directed to this product before any effect."""

from typing import Any

import pytest

from moaref_api.events.handlers import on_dsr_requested
from moaref_api.platform.paths import segment


def test_current_and_legacy_request_identifiers() -> None:
    for ref in ("dsrr_test", "dsr_1", "legacy:2026-12.4"):
        assert segment(ref) is not None


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["access", "delete"])
@pytest.mark.parametrize(
    ("ref", "products"),
    [
        (None, ["moaref"]),
        (12, ["moaref"]),
        ("", ["moaref"]),
        ("..", ["moaref"]),
        ("part/other", ["moaref"]),
        ("query?x", ["moaref"]),
        ("ref#field", ["moaref"]),
        ("a%20b", ["moaref"]),
        ("dsrr_test", []),
        ("dsrr_test", ["unrelated"]),
        ("dsrr_test", "moaref"),
        ("dsrr_test", None),
    ],
)
async def test_skips_unaddressed_or_unreportable_request_before_any_work(
    kind: str, ref: object, products: object
) -> None:
    # Deliberately no database or service adapter. Touching either must fail this check.
    unused: Any = object()
    data = {
        "dsr_id": ref,
        "kind": kind,
        "products": products,
        "subject": {"user_id": "usr_demo", "emails": ["demo@example.test"]},
    }
    await on_dsr_requested(unused, unused, {"type": "core.dsr.requested", "data": data})
