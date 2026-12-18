"""Reward forecast: what the organisation has paid, what it already owes and what comes due, by
Jalali month.

Nothing here is an estimate: every amount is a reward that exists. A reward waiting for the end of
probation falls in the month its probation ends; the part on hold is shown beside it, because a
hold stops the money until a person lifts it. Rewards past probation (eligible, approved, in a
payroll file) are the pipeline: money owed now, whichever month it started in.
"""

from collections import defaultdict
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from moaref_api.models.reward import Reward
from moaref_api.schemas.rewards import ForecastMonth, ForecastSum, RewardForecast
from moaref_api.services.common import TEHRAN, today_tehran
from moaref_api.services.rewards import hold_active, start_of_day_tehran_date
from moaref_common.jalali import add_months, month_bounds, to_jalali
from moaref_common.money import Money

PIPELINE = ("eligible", "approved", "exported")
MAX_AHEAD = 12
MAX_BACK = 12


class Tally:
    """A count and a sum of Rials that grow one reward at a time."""

    def __init__(self) -> None:
        self.count = 0
        self.amount = 0

    def add(self, reward: Reward) -> None:
        self.count += 1
        self.amount += reward.amount_irr

    def out(self) -> ForecastSum:
        return ForecastSum(count=self.count, amount=Money(amount=self.amount))


def months_around(today: date, back: int, ahead: int) -> list[tuple[int, int]]:
    """The Jalali months from ``back`` before this one to ``ahead`` after it, oldest first."""
    this = to_jalali(today)
    return [add_months(this.year, this.month, delta) for delta in range(-back, ahead + 1)]


async def build(
    session: AsyncSession, *, ahead: int = 6, back: int = 3, program_id: str | None = None
) -> RewardForecast:
    today = today_tehran()
    months = months_around(today, back, ahead)
    first = month_bounds(*months[0])[0]
    last = month_bounds(*months[-1])[1]
    year_start = month_bounds(to_jalali(today).year, 1)[0]
    paid_since = start_of_day_tehran_date(min(first, year_start))
    stmt = select(Reward).where(
        or_(
            Reward.status.in_(("pending_probation", *PIPELINE)),
            (Reward.status == "paid") & (Reward.paid_at >= paid_since),
        )
    )
    if program_id:
        stmt = stmt.where(Reward.program_id == program_id)
    rewards = (await session.scalars(stmt)).all()

    expected: dict[tuple[int, int], Tally] = defaultdict(Tally)
    held: dict[tuple[int, int], Tally] = defaultdict(Tally)
    paid: dict[tuple[int, int], Tally] = defaultdict(Tally)
    pipeline = {status: Tally() for status in PIPELINE}
    overdue, upcoming, on_hold, later, paid_year = Tally(), Tally(), Tally(), Tally(), Tally()
    for reward in rewards:
        if reward.status == "pending_probation":
            due = reward.eligible_at
            if hold_active(reward):
                on_hold.add(reward)
            if due < today:
                overdue.add(reward)
            if due > last:
                later.add(reward)
                continue
            # what is already past its date still has to be confirmed: it sits in this month
            key = to_jalali(max(due, today))
            bucket = held if hold_active(reward) else expected
            bucket[(key.year, key.month)].add(reward)
            upcoming.add(reward)
        elif reward.status == "paid":
            if reward.paid_at is None:
                continue
            day = reward.paid_at.astimezone(TEHRAN).date()
            if day >= year_start:
                paid_year.add(reward)
            if first <= day <= last:
                at = to_jalali(day)
                paid[(at.year, at.month)].add(reward)
        else:
            pipeline[reward.status].add(reward)

    this = to_jalali(today)
    return RewardForecast(
        today=today,
        months=[
            ForecastMonth(
                month=f"{jy:04d}-{jm:02d}",
                starts_on=month_bounds(jy, jm)[0],
                ends_on=month_bounds(jy, jm)[1],
                current=(jy, jm) == (this.year, this.month),
                paid=paid[(jy, jm)].out(),
                expected=expected[(jy, jm)].out(),
                on_hold=held[(jy, jm)].out(),
            )
            for jy, jm in months
        ],
        pipeline={status: tally.out() for status, tally in pipeline.items()},
        upcoming=upcoming.out(),
        overdue=overdue.out(),
        on_hold=on_hold.out(),
        later=later.out(),
        paid_this_year=paid_year.out(),
    )
