"""The organisation's Bale or Telegram bot (ADR 0016): HR connects it at Core from settings, and
Core delivers its updates to the hook here."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Request, status
from pydantic import BaseModel, Field

from moaref_api.access import Actor, requires
from moaref_api.db import SessionMaker
from moaref_api.deps import PlatformDep, TenantDB, get_sessionmaker
from moaref_api.errors import problem_responses
from moaref_api.idempotency import IdempotentRoute
from moaref_api.models.member import BotConnection
from moaref_api.ratelimit import KeyValue, counters
from moaref_api.services import messenger

router = APIRouter(route_class=IdempotentRoute)

VIEW = requires("moaref.settings:read", "org:admin", "org:hr")
# Core lets only the organisation's owner or admins connect a bot; it answers for itself
ADMIN = requires("moaref.settings:write", "org:admin", human_only=True)


class BotIn(BaseModel):
    provider: Literal["bale", "telegram"]
    # the token BotFather (or Bale's bot father) gave; passed to Core, never stored or logged here
    bot_token: str = Field(
        min_length=20, max_length=100, pattern=r"^\d{3,20}:[A-Za-z0-9_-]{20,80}$"
    )


class BotOut(BaseModel):
    id: str
    provider: str
    bot_username: str
    title: str | None
    deep_link: str = Field(description="The bot's page in the messenger")


class PingOut(BaseModel):
    id: str
    status: Literal["pending", "delivered", "dead"]
    response_status: int | None = None
    error: str | None = None


def _bot(row: BotConnection) -> BotOut:
    page = "https://ble.ir/{bot}" if row.provider == "bale" else "https://t.me/{bot}"
    return BotOut(
        id=row.id,
        provider=row.provider,
        bot_username=row.bot_username,
        title=row.title,
        deep_link=page.format(bot=row.bot_username),
    )


@router.get("/settings/bots", tags=["settings"], summary="The organisation's connected bots")
async def list_bots(session: TenantDB, actor: Annotated[Actor, Depends(VIEW)]) -> list[BotOut]:
    return [_bot(row) for row in await messenger.live(session)]


@router.post(
    "/settings/bots",
    status_code=status.HTTP_201_CREATED,
    tags=["settings"],
    summary="Connect the organisation's Bale or Telegram bot at Resana Core",
    responses=problem_responses(409, 422),
)
async def connect_bot(
    data: BotIn, session: TenantDB, platform: PlatformDep, actor: Annotated[Actor, Depends(ADMIN)]
) -> BotOut:
    return _bot(
        await messenger.connect(
            session, platform, actor, provider=data.provider, bot_token=data.bot_token
        )
    )


@router.delete(
    "/settings/bots/{connection_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["settings"],
    summary="Disconnect the bot (members' chats with it are unlinked)",
)
async def disconnect_bot(
    connection_id: str,
    session: TenantDB,
    platform: PlatformDep,
    actor: Annotated[Actor, Depends(ADMIN)],
) -> None:
    await messenger.disconnect(session, platform, actor, connection_id)


@router.post(
    "/settings/bots/ping",
    tags=["settings"],
    summary="Ask Core for a test delivery to Moaref's bot hook, and how it went",
    responses=problem_responses(429),
)
async def ping_hook(platform: PlatformDep, actor: Annotated[Actor, Depends(ADMIN)]) -> PingOut:
    return PingOut.model_validate(await messenger.ping(platform, actor))


@router.post(
    "/hooks/messenger",
    tags=["service"],
    summary="Bot updates (and pings) from Resana Core, signed with a resana-hook+jwt",
    responses=problem_responses(401),
)
async def messenger_hook(
    request: Request,
    sessionmaker: Annotated[SessionMaker, Depends(get_sessionmaker)],
    platform: PlatformDep,
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    body = await request.body()
    delivery = await messenger.verify(authorization, body)
    if delivery["type"] != "update":  # a ping (or a type this version does not know)
        return {"ok": True}
    kv: KeyValue = request.app.state.kv
    return await messenger.receive(sessionmaker, platform, kv, counters(request), delivery)
