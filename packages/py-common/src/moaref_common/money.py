"""Money on the wire: integer Rials, ``{"amount": 150000000, "currency": "IRR"}`` (README §7)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# Ten trillion Toman: far above any reward, and low enough that a payroll batch of 2,000 rewards
# boosted five times by a campaign still fits in PostgreSQL's bigint.
MAX_RIALS = 10**14


class Money(BaseModel):
    model_config = ConfigDict(frozen=True)

    amount: int = Field(ge=0, description="Whole Rials")
    currency: Literal["IRR"] = "IRR"

    @classmethod
    def from_toman(cls, toman: int) -> Money:
        return cls(amount=toman * 10)

    @property
    def toman(self) -> int:
        return self.amount // 10


class MoneyIn(Money):
    """Money in a request: capped, so stored amounts and the totals made of them stay in range."""

    amount: int = Field(ge=0, le=MAX_RIALS, description="Whole Rials")
