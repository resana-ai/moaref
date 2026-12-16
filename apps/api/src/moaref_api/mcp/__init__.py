"""MCP server of this product, mounted at ``/mcp`` (Streamable HTTP, stateless JSON); ADR 0018.

- Core's MCP gateway publishes the tools as ``moaref.<tool>`` with the class the manifest gives
  (``tools:`` in ``deploy/resana/product.yaml``); each tool carries the same class in its MCP
  annotations and in :data:`moaref_api.mcp.tools.CATALOG`.
- Every request needs a bearer token Core issued for Moaref: a person's, an agent client's or the
  gateway's delegated one. Without it: 401 with ``WWW-Authenticate: Bearer resource_metadata=…``
  (RFC 9728), whose document names Core as the authorization server.
- Tools authenticate exactly like REST (same token, scope and relation).
- An agent's ``write`` and ``outward`` calls go by Core's ``/policies/check``: allowed, a person's
  approval first (``pending_approval``), or refused. ``critical`` never runs from MCP.
- Every call is audited with the person, the agent and the run.
"""

import hashlib
import hmac
import json
from collections.abc import Callable
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit

import structlog
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError as SdkToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from moaref_api import __version__
from moaref_api.db import SessionMaker, system_session, tenant_session
from moaref_api.errors import Problem
from moaref_api.events.outbox import audit
from moaref_api.mcp.once import HEADER, Keep, MemoryKeep, Once
from moaref_api.platform import Platform
from moaref_api.platform.models import PolicyCheck
from moaref_api.security import Principal, decode_token, ensure_relation, principal_from_claims
from moaref_api.services.common import secret
from moaref_api.services.tombstones import refuse_gone
from moaref_api.settings import Settings

log = structlog.get_logger()

CLAIMS = "moaref_claims"  # the verified token's claims, in the request scope's state


class Authority(StrEnum):
    READ = "read"
    WRITE = "write"
    OUTWARD = "outward"
    CRITICAL = "critical"


def annotations(authority: Authority, title: str, *, idempotent: bool) -> ToolAnnotations:
    """MCP hints that say the same as the class (Core derives a class from them when a manifest
    names none: read-only → read, destructive → critical, open world → outward, else write)."""
    return ToolAnnotations(
        title=title,
        read_only_hint=authority is Authority.READ,
        destructive_hint=authority is Authority.CRITICAL,
        idempotent_hint=idempotent,
        open_world_hint=authority in (Authority.OUTWARD, Authority.CRITICAL),
    )


# The running tool call's arguments as they arrived, before any default: Resana compares them with
# what a person approved.
arrived: ContextVar[dict[str, Any] | None] = ContextVar("moaref_mcp_arguments", default=None)


async def _caller(request: Any) -> str | None:
    """Who calls, from a verified token; None: the tool itself refuses the call."""
    auth = request.headers.get("authorization", "") if request is not None else ""
    if not auth.lower().startswith("bearer "):
        return None
    token = auth[7:].strip()
    try:
        claims = request.scope.get("state", {}).get(CLAIMS) or await decode_token(token)
        who = principal_from_claims(claims, token, request.headers.get("x-resana-org"))
    except Problem:
        return None
    return f"{who.org_id}|{who.sub}"


class Server(MCPServer[Any]):
    """Each call goes through :class:`Once`. ``keep`` is set by :func:`build_mcp`."""

    once = Once(asks_again=frozenset({"pending_approval"}))
    keep: Callable[[], Keep]

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context[Any, Any] | None = None
    ) -> Any:
        tool = self._tool_manager.get_tool(name)
        hints = tool.annotations if tool is not None else None
        reads = bool(hints and hints.read_only_hint)
        request = context.request_context.request if context is not None else None
        key = request.headers.get(HEADER) if request is not None and not reads else None
        sent = deepcopy(arguments)

        async def run() -> Any:
            token = arrived.set(sent)
            try:
                return await super(Server, self).call_tool(name, arguments, context)
            finally:
                arrived.reset(token)

        who = await _caller(request) if tool is not None else None
        if who is None or tool is None:
            return await run()
        return await self.once(
            self.keep(),
            run,
            who=who,
            tool=name,
            arguments=sent,
            key=key,
            output=tool.output_schema,
            approved=bool(not reads and hints and hints.open_world_hint),
        )


@dataclass
class ToolDeps:
    sessionmaker: SessionMaker
    platform: Platform
    state: Any = None  # the app's state: counters and short-lived storage, set once it starts
    app: Any = None  # the API itself: the tools of ``actions.py`` call its routes
    calls: Keep = field(default_factory=MemoryKeep)  # the memory of calls; Valkey once started


class ToolError(SdkToolError):
    """Shown to the agent as a tool error; carries the RFC 9457 slug for machines."""

    def __init__(self, slug: str, message: str) -> None:
        super().__init__(f"{slug}: {message}")
        self.slug = slug


async def authenticate(ctx: Context, tool_deps: ToolDeps) -> Principal:
    """The caller of a tool, from the token :class:`ProtectedResource` verified (as REST does)."""
    request = ctx.request_context.request
    if request is None:
        raise ToolError("unauthenticated", "Authentication required")
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise ToolError("unauthenticated", "Authentication required")
    token = auth[7:].strip()
    try:
        claims = request.scope.get("state", {}).get(CLAIMS) or await decode_token(token)
        principal = principal_from_claims(claims, token, request.headers.get("x-resana-org"))
        await refuse_gone(tool_deps.sessionmaker, principal.sub, principal.org_id)
    except Problem as exc:
        raise ToolError(exc.slug, exc.title) from exc
    return principal


async def permit(
    tool_deps: ToolDeps,
    principal: Principal,
    *,
    scope: str,
    relations: tuple[str, ...] = ("member",),
) -> None:
    """Same checks as the REST endpoint the tool mirrors: the scope and the org relation."""
    if scope not in principal.scopes:
        raise ToolError("insufficient-scope", f"Missing scope {scope}")
    try:
        await ensure_relation(tool_deps.platform, principal, *relations)
    except Problem as exc:
        raise ToolError(exc.slug, exc.title) from exc


@dataclass(frozen=True)
class Proposal:
    """What a person is asked to approve for an agent.

    ``fixed`` must come back unchanged; Core keeps only its ``shown`` form (a masked mobile) and a
    keyed fingerprint of it. ``editable`` the person may change before approving.
    """

    fixed: dict[str, Any]
    editable: dict[str, Any] = field(default_factory=dict)
    shown: dict[str, Any] = field(default_factory=dict)
    title: str | None = None
    summary: dict[str, str] | None = None

    def fingerprint(self, principal: Principal, action: str) -> str:
        message = json.dumps(
            [principal.org_id, principal.sub, principal.agent, action, self.fixed],
            sort_keys=True,
            default=str,
        )
        return hmac.new(secret(), message.encode(), hashlib.sha256).hexdigest()

    def payload(self, fingerprint: str) -> dict[str, Any]:
        shown = {key: self.shown.get(key, value) for key, value in self.fixed.items()}
        return {**shown, **self.editable, "fingerprint": fingerprint}


@dataclass(frozen=True)
class Clearance:
    """Leave to act. ``approval_id``: the person's approval this call runs under; ``edits``: what
    they changed of the editable values; ``reports``: Moaref asked them itself, so it tells Core
    how the action went (Core's gateway does that for the calls it relays)."""

    approval_id: str | None = None
    edits: dict[str, Any] = field(default_factory=dict)
    reports: bool = False


Held = dict[str, Any]  # the contract answer given instead of acting


async def gate(
    tool_deps: ToolDeps,
    principal: Principal,
    *,
    authority: Authority,
    action: str,
    proposal: Proposal | None = None,
    draft_id: str | None = None,
) -> Clearance | Held:
    """Leave to act, or the contract response instead of acting.

    - ``critical``: never executed from MCP → ``{"status": "requires_human", "draft_id": …}``.
    - ``write`` and ``outward`` by an agent go by Core's ``/policies/check``; when a person must
      decide → ``{"status": "pending_approval", "approval_id": …}``. The same call after they
      approved passes once (Core's one-shot grant), with their edits.
    - Core lets a call through only for the content that was approved. When its gateway asked the
      person, that is the arguments as they arrived. When Moaref asked, it is the masked card, so
      an approved card is checked with that same card (a candidate's number stays in Moaref).
    - People acting themselves and reads are not gated.
    """
    if authority is Authority.CRITICAL:
        return {"status": "requires_human", "draft_id": draft_id}
    if authority is Authority.READ or principal.agent is None:
        return Clearance()
    proposal = proposal or Proposal(fixed={})
    platform = tool_deps.platform
    check = await _check(tool_deps, principal, action, arrived.get() or {})
    if check.decision == "allow":
        if check.approval_id is None:
            return Clearance()
        return await _approved(tool_deps, principal, action, proposal, check.approval_id)
    payload = proposal.payload(proposal.fingerprint(principal, action))
    # the same request is one approval; Core refuses a key reused for another body
    key = hashlib.sha256(
        json.dumps(
            [principal.agent, principal.sub, principal.org_id, action, payload],
            sort_keys=True,
            default=str,
        ).encode()
    ).hexdigest()
    for _ in range(3):
        approval = await platform.request_approval(
            agent=principal.agent,
            on_behalf_of=principal.sub,
            action=action,
            payload=payload,
            org_id=principal.org_id,
            key=key,
            title=proposal.title,
            summary=proposal.summary,
            editable=sorted(proposal.editable),
        )
        status = approval.get("status")
        if status == "pending":
            return {"status": "pending_approval", "approval_id": str(approval["id"])}
        if status == "rejected":
            raise ToolError("approval-declined", "The person declined this request")
        if status == "changes_requested":
            raise ToolError("approval-declined", "The person asked for a different request")
        if status == "approved":
            approved = approval.get("approved_payload") or payload
            check = await _check(tool_deps, principal, action, approved)
            if check.decision == "allow" and check.approval_id is not None:
                return await _approved(tool_deps, principal, action, proposal, check.approval_id)
        # approved and used, or expired: the same call asked again is a new request
        key = f"{key}:{approval['id']}"
    raise ToolError("approval-unavailable", "Could not ask the person; try again later")


async def _check(
    tool_deps: ToolDeps, principal: Principal, action: str, content: dict[str, Any]
) -> PolicyCheck:
    try:
        check = await tool_deps.platform.policy_check(
            agent=str(principal.agent),
            on_behalf_of=principal.sub,
            action=action,
            org_id=principal.org_id,
            arguments=content,
            run_id=principal.run_id,
        )
    except Problem as exc:
        raise ToolError(exc.slug, exc.title) from exc
    if check.decision == "deny":
        raise ToolError("forbidden", check.reason or "Not allowed by the autonomy policy")
    return check


async def _approved(
    tool_deps: ToolDeps, principal: Principal, action: str, proposal: Proposal, approval_id: str
) -> Clearance:
    """A person's approval let this call through: it must be the call they approved."""
    org_id = str(principal.org_id)
    approval = await tool_deps.platform.get_approval(approval_id, org_id)
    if approval is None:
        if principal.via_core:
            # Core's gateway asked the person and relays the very call they approved
            return Clearance(approval_id=approval_id)
        raise ToolError("approval-mismatch", "This call was not approved; ask again")
    approved = approval.get("approved_payload") or {}
    if approval.get("status") != "approved" or approved.get("fingerprint") != proposal.fingerprint(
        principal, action
    ):
        await _outcome(tool_deps, approval_id, org_id, ok=False, result={"reason": "mismatch"})
        raise ToolError(
            "approval-mismatch", "This call is not the one the person approved; ask again"
        )
    edits = {key: approved.get(key) for key in proposal.editable if key in approved}
    return Clearance(approval_id=approval_id, edits=edits, reports=True)


async def settle(
    tool_deps: ToolDeps,
    principal: Principal,
    *,
    authority: Authority,
    action: str,
    clearance: Clearance,
    ok: bool,
    input: dict[str, Any],
    output: dict[str, Any],
) -> None:
    """Tell Core what an agent's change did, so the person's approvals and the agent's daily caps
    see it: the approval's outcome when Moaref asked for it, else a ledger entry. Calls Core's
    gateway relayed are its to record. ``input``/``output`` hold ids and enums only."""
    if principal.agent is None or authority is Authority.READ or principal.org_id is None:
        return
    try:
        if clearance.reports and clearance.approval_id:
            await _outcome(tool_deps, clearance.approval_id, principal.org_id, ok=ok, result=output)
        elif ok and not principal.via_core:
            await tool_deps.platform.record_agent_action(
                org_id=principal.org_id,
                agent=principal.agent,
                action=action,
                on_behalf_of=principal.sub,
                run_id=principal.run_id,
                approval_id=clearance.approval_id,
                input=input,
                output=output,
            )
    except Problem as exc:  # the action itself is done; Core hears of it in the audit log
        log.warning("mcp.settle_failed", action=action, problem=exc.slug)


async def _outcome(
    tool_deps: ToolDeps, approval_id: str, org_id: str, *, ok: bool, result: dict[str, Any]
) -> None:
    try:
        await tool_deps.platform.approval_outcome(
            approval_id=approval_id,
            org_id=org_id,
            status="executed" if ok else "failed",
            result=result,
        )
    except Problem as exc:
        log.warning("mcp.approval_outcome_failed", approval_id=approval_id, problem=exc.slug)


async def record_call(
    tool_deps: ToolDeps,
    principal: Principal,
    *,
    tool: str,
    authority: Authority,
    outcome: str,
    details: dict[str, Any] | None = None,
) -> None:
    """Every tool call in the audit trail: the person, the agent, its run and how it ended (ids
    and enums only)."""
    entry = {
        "class": authority.value,
        "outcome": outcome,
        "via": "core" if principal.via_core else "direct",
        **({"run_id": principal.run_id} if principal.run_id else {}),
        **(details or {}),
    }
    sessions = (
        tenant_session(tool_deps.sessionmaker, principal.org_id)
        if principal.org_id
        else system_session(tool_deps.sessionmaker)
    )
    async with sessions as session:
        audit(
            session,
            tenant_id=principal.org_id,
            actor=principal.sub,
            agent=principal.agent,
            action=f"mcp.{tool}",
            target=f"mcp:{tool}",
            details=entry,
        )


# ---- protected resource (RFC 9728) ---------------------------------------------------------------


def resource_url(request: Request, settings: Settings) -> str:
    """This MCP server's address as clients use it (``MOAREF_MCP_URL``, else the request's own)."""
    if settings.mcp_url is not None:
        return str(settings.mcp_url).rstrip("/")
    return f"{request.url.scheme}://{request.url.netloc}/mcp"


def metadata_url(resource: str) -> str:
    """Where the RFC 9728 document of ``resource`` is served: the well-known path goes between
    the API's base and ``/mcp``. With the API at the host's root this is exactly RFC 9728 §3.1;
    behind a prefix (``/api`` in Helm) the prefix stays in front, because only paths under it
    reach the API. The 401 challenge names this URL, which MCP clients look at first (ADR 0018)."""
    parts = urlsplit(resource)
    base = parts.path.removesuffix("/mcp")
    return f"{parts.scheme}://{parts.netloc}{base}/.well-known/oauth-protected-resource/mcp"


async def protected_resource_metadata(request: Request) -> JSONResponse:
    """RFC 9728 document of ``/mcp``: Core is the authorization server that issues its tokens."""
    from moaref_api.mcp.tools import CATALOG

    settings: Settings = request.app.state.settings
    return JSONResponse(
        {
            "resource": resource_url(request, settings),
            "authorization_servers": [str(settings.oidc_issuer).rstrip("/")],
            "scopes_supported": sorted({scope for _, scope in CATALOG.values()}),
            "bearer_methods_supported": ["header"],
            "resource_name": "Moaref",
        },
        headers={"Cache-Control": "public, max-age=3600"},
    )


class ProtectedResource:
    """Lets through only requests with a token Core issued for Moaref; the claims ride along so
    the tools do not verify the token twice. Anything else gets 401 and the RFC 9728 challenge."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        header = request.headers.get("authorization", "")
        invalid = False
        if header.lower().startswith("bearer "):
            try:
                claims = await decode_token(header[7:].strip())
            except Problem:
                invalid = True
            else:
                scope.setdefault("state", {})[CLAIMS] = claims
                await self.app(scope, receive, send)
                return
        metadata = metadata_url(resource_url(request, self.settings))
        challenge = f'Bearer resource_metadata="{metadata}"'
        body: dict[str, str] = {"error": "unauthorized"}
        if invalid:
            description = "The token is invalid, expired or not issued for Moaref"
            challenge += f', error="invalid_token", error_description="{description}"'
            body = {"error": "invalid_token", "error_description": description}
        response = JSONResponse(body, status_code=401, headers={"WWW-Authenticate": challenge})
        await response(scope, receive, send)


def build_mcp(settings: Settings, tool_deps: ToolDeps) -> tuple[MCPServer[Any], ASGIApp]:
    from moaref_api.mcp.tools import register

    server = Server(
        "moaref",
        version=__version__,
        instructions=(
            "Moaref (employee referrals) tools. Every tool has an authority class "
            "(read | write | outward | critical); an agent's outward calls wait for the person's "
            "approval unless they let it act within limits, and critical actions need a person: "
            "open_person_step gives the page for it."
        ),
    )
    server.keep = lambda: tool_deps.calls
    register(server, tool_deps)
    app = server.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=settings.mcp_allowed_hosts),
    )
    # Alias the SDK route inside its ASGI app so both URLs retain all transport checks.
    transport = next(r for r in app.routes if isinstance(r, Route) and r.path == "/mcp")
    app.router.routes.append(Route("/mcp/", endpoint=transport.endpoint, methods=transport.methods))
    return server, ProtectedResource(app, settings)
