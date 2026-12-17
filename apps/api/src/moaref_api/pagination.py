"""Cursor pagination (README §7).

``?limit=`` (default 20, max 100) and ``?cursor=`` → ``{"items": [...], "next_cursor": ...}``.
"""

import base64
import binascii
import json
from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Any

from fastapi import Query
from pydantic import BaseModel
from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from moaref_api.domain.search import matcher
from moaref_api.errors import Problem
from moaref_api.schemas.common import FIRST_YEAR, LAST_YEAR
from moaref_api.textguard import unstorable
from moaref_common.persian import search_key


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None = None
    total: int | None = None


def encode_cursor(created_at: datetime, row_id: str) -> str:
    raw = json.dumps([created_at.isoformat(), row_id]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        created_at, row_id = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        at, row_id = datetime.fromisoformat(created_at), str(row_id)
    except (ValueError, TypeError, binascii.Error) as exc:
        raise Problem(400, "invalid-cursor", "Invalid cursor") from exc
    # only what a page of this API could have ended on, not a time or id PostgreSQL rejects
    if at.tzinfo is None or not FIRST_YEAR <= at.year <= LAST_YEAR or unstorable(row_id):
        raise Problem(400, "invalid-cursor", "Invalid cursor")
    return at, row_id


Limit = Annotated[int, Query(ge=1, le=100, description="Page size (default 20, max 100)")]
Cursor = Annotated[
    str | None, Query(description="Opaque cursor from the previous page's next_cursor")
]


async def paginate[M](
    session: AsyncSession,
    stmt: Select[M],
    *,
    created_at: InstrumentedAttribute[datetime],
    id_: InstrumentedAttribute[str],
    limit: int,
    cursor: str | None,
    ascending: bool = False,
) -> tuple[Sequence[M], str | None]:
    """Keyset pagination, newest first (or oldest first), stable under concurrent inserts.

    ``created_at`` may be any timestamp column that, with the id, orders the rows uniquely.
    """
    if cursor:
        at, row_id = decode_cursor(cursor)
        if ascending:
            stmt = stmt.where(or_(created_at > at, and_(created_at == at, id_ > row_id)))
        else:
            stmt = stmt.where(or_(created_at < at, and_(created_at == at, id_ < row_id)))
    order = (created_at.asc(), id_.asc()) if ascending else (created_at.desc(), id_.desc())
    rows = list((await session.scalars(stmt.order_by(*order).limit(limit + 1))).all())
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last: Any = rows[-1]
        next_cursor = encode_cursor(getattr(last, created_at.key), getattr(last, id_.key))
    return rows, next_cursor


def matching[M](found: list[M], limit: int, cursor: str | None) -> tuple[list[M], str | None]:
    """One page of rows that were searched as a whole; the cursor is a place in that list."""
    if cursor and not (cursor.isascii() and cursor.isdigit()):
        raise Problem(400, "invalid-cursor", "Invalid cursor")
    first = int(cursor or 0)
    end = first + limit
    return found[first:end], str(end) if end < len(found) else None


async def total_of(session: AsyncSession, stmt: Select[Any]) -> int:
    """How many rows the filters leave, not only how many are on this page."""
    rows = stmt.order_by(None).subquery()
    return int(await session.scalar(select(func.count()).select_from(rows)) or 0)


def exact_text(column: InstrumentedAttribute[str | None], value: str) -> Any:
    """Compare a normalized facet without treating underscores or percent as wildcards."""
    return func.lower(func.replace(column, "\u200c", " ")) == search_key(value)


async def search_page[M](
    session: AsyncSession,
    stmt: Select[M],
    *,
    query: str,
    fields: tuple[InstrumentedAttribute[Any], ...],
    created_at: InstrumentedAttribute[datetime],
    id_: InstrumentedAttribute[str],
    limit: int,
    cursor: str | None,
) -> tuple[Sequence[M], str | None, int]:
    """Count the whole authorized selection, but only hydrate one page of models.

    Persian and Finglish search uses the same matcher as the employee portal. Stream
    the visible search columns in bounded batches. A timestamp and id break ties
    on a bulk import and keep the next page stable across new inserts.
    """
    marker = None
    offset = 0
    if cursor:
        if len(cursor) > 512:
            raise Problem(400, "invalid-cursor", "Invalid cursor")
        if cursor.isascii() and cursor.isdigit():
            # Existing search URLs used decimal offsets.
            offset = int(cursor)
        else:
            marker = decode_cursor(cursor)
    projection = (
        stmt.with_only_columns(created_at, id_, *fields)
        .order_by(created_at.desc(), id_.desc())
        .execution_options(yield_per=256)
    )
    page_ids: list[str] = []
    last = None
    more = False
    count = 0
    check = matcher(query)
    stream = await session.stream(projection)
    try:
        async for partition in stream.partitions(256):
            for row in partition:
                stamp, row_id = row[0], row[1]
                if not check(" ".join(filter(None, row[2:]))):
                    continue
                count += 1
                if count <= offset or (marker and (stamp, row_id) >= marker):
                    continue
                if len(page_ids) == limit:
                    more = True
                    continue
                page_ids.append(row_id)
                last = (stamp, row_id)
    finally:
        await stream.close()
    if not page_ids:
        return [], None, count
    rows = (
        await session.scalars(stmt.where(id_.in_(page_ids)).order_by(created_at.desc(), id_.desc()))
    ).all()
    return rows, encode_cursor(*last) if more and last else None, count
