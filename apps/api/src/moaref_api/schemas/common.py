from datetime import date
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field
from pydantic_core import PydanticCustomError

from moaref_common.jalali import month_bounds
from moaref_common.money import Money

__all__ = [
    "MAX_INT",
    "JalaliMonth",
    "LinkHost",
    "Me",
    "Money",
    "OrgOut",
    "PlausibleDate",
    "PlausibleDatetime",
]

# The years a person may enter: windows, probation ends and Tehran midnights counted from them stay
# far from the ends of Python's calendar, where date arithmetic overflows.
FIRST_YEAR, LAST_YEAR = 1900, 2100
# PostgreSQL's integer: a version or count a request carries is compared with such a column.
MAX_INT = 2**31 - 1


def _in_range[D: date](value: D) -> D:
    if not FIRST_YEAR <= value.year <= LAST_YEAR:
        raise PydanticCustomError(
            "date_out_of_range",
            "The year must be between {first} and {last}",
            {"first": FIRST_YEAR, "last": LAST_YEAR},
        )
    return value


def _jalali_month(value: str) -> str:
    year, month = (int(part) for part in value.split("-"))
    try:
        first, last = month_bounds(year, month)
    except ValueError:  # beyond the years the Jalali algorithm covers
        first = last = date.min
    if first.year < FIRST_YEAR or last.year > LAST_YEAR:
        raise PydanticCustomError(
            "date_out_of_range",
            "The month must fall between {first} and {last}",
            {"first": FIRST_YEAR, "last": LAST_YEAR},
        )
    return value


# Every date or time a request carries: an absurd year is a 422 like any other invalid input. A time
# needs its offset, since it is compared with the API's own aware times.
PlausibleDate = Annotated[date, AfterValidator(_in_range)]
PlausibleDatetime = Annotated[AwareDatetime, AfterValidator(_in_range)]
# A Jalali month as payroll batches and hiring numbers name it, e.g. 1405-08
JalaliMonth = Annotated[
    str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"), AfterValidator(_jalali_month)
]


def _link(value: str) -> str:
    if value.startswith(("http://", "https://")):
        try:
            host = urlsplit(value).hostname
        except ValueError:  # an unbalanced "[" or a character that normalises to "/" in the host
            host = None
        if not host:
            raise PydanticCustomError("url_parsing", "Input should be a URL with a valid host")
    return value


# For a web address a person types (a job's page, a webhook, an ATS endpoint), after its Field in
# ``Annotated[str, Field(...), LinkHost]``: kept as typed, but its host must parse, or a page or
# client trips over it later.
LinkHost = AfterValidator(_link)


class OrgOut(BaseModel):
    id: str
    name: str
    role: str | None = None


class Me(BaseModel):
    """Who is calling, in which organisation, and what they may do here."""

    id: str
    name: str
    org_id: str | None
    orgs: list[OrgOut]
    relations: list[str]
    scopes: list[str]
    is_agent: bool
