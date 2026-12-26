"""Who counts as the same person: the mobile verified at Core. A typed e-mail is a hint for HR."""

from typing import Any, cast

import pytest
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.models import DuplicateDecision, Referral
from moaref_api.services import intake

pytestmark = pytest.mark.anyio


class Session:
    """Answers one row and keeps what was asked and added."""

    def __init__(self, row: Referral | None) -> None:
        self.row = row
        self.asked: list[str] = []
        self.added: list[Any] = []

    async def scalar(self, statement: Any) -> Referral | None:
        dialect = postgresql.dialect()  # type: ignore[no-untyped-call]
        self.asked.append(str(statement.compile(dialect=dialect)))
        return self.row

    async def scalars(self, statement: Any) -> Session:
        await self.scalar(statement)
        return self

    def all(self) -> list[Referral]:
        return [self.row] if self.row else []

    def add(self, row: Any) -> None:
        self.added.append(row)


def _referral(key: str, mobile: str) -> Referral:
    return Referral(
        id=key,
        tenant_id="org_test",
        job_id="job_1",
        mobile_key=mobile,
        email_key="same-email",
        status="submitted",
        credit="primary",
        duplicate_state="none",
    )


async def test_only_the_mobile_finds_the_same_person() -> None:
    session = Session(None)
    await intake._same_person(cast(AsyncSession, session), _referral("ref_2", "mobile-2"))
    where = session.asked[0].split("WHERE", 1)[1]
    assert "mobile_key =" in where
    assert "email_key" not in where


async def test_an_equal_email_only_asks_hr_to_look() -> None:
    first, second = _referral("ref_1", "mobile-1"), _referral("ref_2", "mobile-2")
    session = Session(first)
    assert await intake._suggest_same_email(cast(AsyncSession, session), second)
    assert (first.status, first.credit, first.duplicate_state) == ("submitted", "primary", "none")
    assert (second.status, second.credit) == ("submitted", "primary")
    assert second.duplicate_state == "suggested"
    [decision] = session.added
    assert isinstance(decision, DuplicateDecision)
    assert (decision.signals, decision.outcome) == (["email"], "suggested")
    assert decision.matched_referral_id == first.id
