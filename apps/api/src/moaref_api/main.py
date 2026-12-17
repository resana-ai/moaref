from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis
from starlette.routing import Route

from moaref_api import __version__
from moaref_api.ai import Drafts
from moaref_api.api.v1 import internal as internal_routes
from moaref_api.api.v1 import router as v1
from moaref_api.db import create_sessionmaker
from moaref_api.errors import install_problem_handlers, problem_only_openapi
from moaref_api.health import router as health
from moaref_api.idempotency import MemoryStore, RedisStore
from moaref_api.mcp import ToolDeps, build_mcp, protected_resource_metadata
from moaref_api.mcp.once import RedisKeep
from moaref_api.observability import setup_telemetry
from moaref_api.platform import Platform
from moaref_api.problems import register as register_problems
from moaref_api.ratelimit import (
    MemoryCounters,
    MemoryKeyValue,
    RedisCounters,
    RedisKeyValue,
    WithoutRateLimits,
)
from moaref_api.settings import Settings, get_settings
from moaref_api.spare import Spare
from moaref_api.textguard import TextGuard
from moaref_common.body_limit import BodyLimit


def build_platform(settings: Settings) -> Platform:
    from moaref_api.platform.http import HttpPlatform

    return HttpPlatform(settings)


OPENAPI_TAGS = [
    {"name": "me", "description": "The caller, and everything a referrer does"},
    {"name": "programs", "description": "Programs, reward rules and versioned terms"},
    {"name": "jobs", "description": "Referable jobs"},
    {"name": "campaigns", "description": "Time-boxed reward boosts"},
    {"name": "members", "description": "Referrers and invitations"},
    {"name": "referrals", "description": "Confirmed referrals in the HR panel"},
    {"name": "appeals", "description": "Referrers' appeals"},
    {"name": "rewards", "description": "Rewards and their approval"},
    {"name": "payroll", "description": "Payroll batches and file mappings"},
    {"name": "ats", "description": "Sync destinations and inbound status"},
    {"name": "reports", "description": "Reports and monthly hiring numbers"},
    {"name": "exports", "description": "Asynchronous exports"},
    {"name": "saved-views", "description": "Personal saved views"},
    {"name": "settings", "description": "Organisation settings"},
    {"name": "webhooks", "description": "Customer webhooks of public events"},
    {"name": "activity", "description": "Product activity and audit view"},
    {"name": "imports", "description": "File uploads for imports"},
    {"name": "public", "description": "Candidate pages (single-use tokens, Sign in with Resana)"},
    {"name": "service", "description": "Calls from Resana Core"},
    {"name": "ops", "description": "Resana operations"},
]


def create_app(platform: Platform | None = None) -> FastAPI:
    settings = get_settings()
    register_problems()
    engine, sessionmaker = create_sessionmaker(
        str(settings.database_url),
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )
    platform = platform or build_platform(settings)
    tool_deps = ToolDeps(sessionmaker=sessionmaker, platform=platform)
    mcp_server, mcp_app = build_mcp(settings, tool_deps)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        redis = (
            Redis.from_url(str(settings.redis_url), socket_connect_timeout=2, socket_timeout=2)
            if settings.redis_url
            else None
        )
        store: Any = MemoryStore()
        counters: Any = MemoryCounters()
        kv: Any = MemoryKeyValue()
        if redis:
            tool_deps.calls = RedisKeep(redis)
            store = Spare(RedisStore(redis), store)
            counters = Spare(RedisCounters(redis), counters)
            kv = Spare(RedisKeyValue(redis), kv)
        app.state.idempotency = store
        app.state.counters = counters if settings.rate_limits else WithoutRateLimits(counters)
        app.state.kv = kv
        app.state.drafts = Drafts(platform, enabled=settings.ai_enabled)
        async with mcp_server.session_manager.run():
            try:
                yield
            finally:
                app.state.shutting_down = True
                if redis is not None:
                    await redis.aclose()
                await platform.aclose()
                await engine.dispose()

    app = FastAPI(
        title="moaref API",
        version=__version__,
        description="moaref — part of Resana AI. Conventions: README §7 of the Resana docs.",
        lifespan=lifespan,
        openapi_tags=OPENAPI_TAGS,
        generate_unique_id_function=lambda route: route.name,  # operationId = function name
    )
    tool_deps.state = app.state
    tool_deps.app = app
    app.state.sessionmaker = sessionmaker
    app.state.platform = platform
    app.state.settings = settings
    install_problem_handlers(app)
    problem_only_openapi(app)
    app.add_middleware(TextGuard)  # inside CORS, so its 422 carries the CORS headers too
    app.add_middleware(BodyLimit)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[
            "ETag",
            "Location",
            "X-Next-Cursor",
            "X-Total-Count",
            "RateLimit-Limit",
            "RateLimit-Remaining",
            "RateLimit-Reset",
        ],
    )
    app.include_router(health)
    app.include_router(v1, prefix="/v1")
    app.include_router(internal_routes)  # moaref-share only; token-protected, not in OpenAPI
    # MCP server (Streamable HTTP) for Core's MCP gateway and agents, and its RFC 9728 document
    for path in (
        "/.well-known/oauth-protected-resource/mcp",
        "/.well-known/oauth-protected-resource",
    ):
        app.add_api_route(path, protected_resource_metadata, include_in_schema=False)
    # Core posts to /mcp without following redirects. Older clients use /mcp/.
    for path in ("/mcp", "/mcp/"):
        app.router.routes.append(Route(path, endpoint=mcp_app))
    setup_telemetry(
        app,
        service_name="moaref-api",
        endpoint=settings.otel_endpoint,
        log_level=settings.log_level,
    )
    return app


def __getattr__(name: str) -> FastAPI:
    # `uvicorn moaref_api.main:app` builds the app lazily, so importing this module needs no env.
    if name == "app":
        return create_app()
    raise AttributeError(name)
