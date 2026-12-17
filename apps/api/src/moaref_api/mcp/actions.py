"""The tools that mirror one action of a page.

An action names a REST route. Its input schema is the route's own model and its handler calls that
route inside this process with the caller's own token, so rights, organisation, rules and records
are the route's. An answer holds only the fields the action names in ``keep``. An agent's ``write``
and ``outward`` actions go by :func:`moaref_api.mcp.gate` before their route is called.
"""

import inspect
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from functools import cache
from typing import Annotated, Any, get_args, get_origin
from urllib.parse import quote

import httpx
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from mcp.server.mcpserver import Context, MCPServer
from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from pydantic.fields import FieldInfo

from moaref_api.db import tenant_session
from moaref_api.mcp import Authority, Clearance, Proposal, ToolDeps, ToolError, gate, settle
from moaref_api.mcp.needed import decides, left_out
from moaref_api.mcp.rows import Rows, RowsFrom
from moaref_api.settings import get_settings

IDENTIFIER = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$"
PATH_PART = re.compile(r"{(\w+)}")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
MOBILE = re.compile(r"(?<!\d)(?:\+98|0098|0)9\d{9}(?!\d)")
# what a change answers with, beside the fields an action names itself
CHANGED = frozenset({"id", "status", "version", "items", "results", "ok", "error", "kind"})
MOST_ROWS = 20
MOST_ASKED = 100
MOST_TEXT = 4000


@dataclass(frozen=True, slots=True)
class Action:
    name: str
    title: str
    route: str
    kind: str
    scope: str
    description: str
    keep: tuple[str, ...] = ()
    page: str = ""
    undo: str = ""
    query: tuple[str, ...] = ()
    omit: tuple[str, ...] = ()
    allowed: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    check: str = ""  # the record is looked up here before a person is asked
    asks: tuple[str, str] = ("", "")  # what the person is asked, in Persian and English


@dataclass(frozen=True, slots=True)
class Call:
    method: str
    path: str
    query: dict[str, Any]
    body: Any
    tagged: bool


@cache
def api_routes() -> dict[str, APIRoute]:
    from moaref_api.api.v1 import (
        ats,
        bot,
        jobs,
        me,
        members,
        programs,
        referrals,
        reports,
        rewards,
        settings,
    )

    modules = (ats, bot, jobs, me, members, programs, referrals, reports, rewards, settings)
    return {
        f"{method} {route.path}": route
        for module in modules
        for route in module.router.routes
        if isinstance(route, APIRoute)
        for method in route.methods or ()
    }


def _dependencies(dependant: Dependant) -> Iterator[Any]:
    for item in dependant.dependencies:
        yield item.call
        yield from _dependencies(item)


def rule_of(route: APIRoute) -> dict[str, Any]:
    """The scope, levels and ``human_only`` the route asks for (:func:`access.requires`)."""
    for call in _dependencies(route.dependant):
        rule = getattr(call, "rule", None)
        if isinstance(rule, dict):
            return rule
    return {}


def body_type(route: APIRoute) -> type[BaseModel] | None:
    for spec in inspect.signature(route.endpoint, eval_str=True).parameters.values():
        if isinstance(spec.annotation, type) and issubclass(spec.annotation, BaseModel):
            return spec.annotation
    return None


def _optional(annotation: Any) -> Any:
    return annotation if type(None) in get_args(annotation) else annotation | None


def _field_type(info: FieldInfo, needed: bool) -> tuple[Any, Any]:
    kind = Annotated[(info.annotation, *info.metadata)] if info.metadata else info.annotation
    if needed:
        return kind, inspect.Parameter.empty
    default = info.get_default(call_default_factory=True)
    note = None if default in (None, [], {}) else f"default: {default}"
    return Annotated[_optional(kind), Field(description=note)], None


def _one_of(choices: tuple[str, ...]) -> Any:
    return Field(pattern=f"^({'|'.join(choices)})$", description=" or ".join(choices))


def reached(action: Action, route: APIRoute, known: Mapping[str, Any]) -> dict[str, Any]:
    """How a read tool gets at the rows that did not fit into its first answer."""
    if action.kind != "read":
        return {}
    found: dict[str, Any] = {"rows_from": (RowsFrom | None, None)}
    if "cursor" in inspect.signature(route.endpoint).parameters and "cursor" not in known:
        found["cursor"] = (str | None, None)
    return found


def answered(res: httpx.Response, call: Call, first: int | None, show: Any) -> dict[str, Any]:
    """What the assistant sees of an answer, with a word about every list that was cut."""
    if not res.content:
        return {}
    raw = res.json()
    if call.path == "/jobs/suggestions" and call.method == "GET" and isinstance(raw, list):
        page: dict[str, Any] = {
            "items": show(raw, Rows(None, MOST_ROWS)),
            "total": int(res.headers["X-Total-Count"]),
            "next_cursor": res.headers.get("X-Next-Cursor"),
        }
        if page["next_cursor"]:
            page["more"] = "There are more rows. Call again with cursor set to next_cursor."
        return page
    rows = Rows(first, MOST_ROWS, int(call.query.get("limit") or 0))
    data = show(raw, rows)
    out = data if isinstance(data, dict) else {"items": data}
    out |= rows.told()
    if isinstance(raw, dict) and raw.get("next_cursor"):
        out["next_cursor"] = raw["next_cursor"]
        out["more"] = "There are more rows: call again with cursor set to next_cursor."
    return out


def query_name(route: APIRoute, field: str) -> str:
    """Expose the same filter names as the API, including aliased status fields."""
    for param in route.dependant.query_params:
        if param.name == field:
            return str(param.alias or param.name)
    return field.rstrip("_")


def parameters(action: Action) -> dict[str, tuple[Any, Any]]:
    route, empty = api_routes()[action.route], inspect.Parameter.empty
    found: dict[str, tuple[Any, Any]] = {}
    for name in PATH_PART.findall(action.route + action.check):
        choices = action.allowed.get(name)
        rule = Field(pattern=IDENTIFIER)
        if choices:
            rule = _one_of(choices)
        found[name] = (Annotated[str, rule], empty)
    given = inspect.signature(route.endpoint, eval_str=True).parameters
    for name in action.query:
        kind = given[name].annotation
        kind = get_args(kind)[0] if get_origin(kind) is Annotated else kind
        needed = given[name].default is empty
        found[query_name(route, name)] = (kind, empty) if needed else (_optional(kind), None)
    body = body_type(route)
    # a PUT replaces the whole section: a value left out would fall back to its default unnoticed
    method = action.route.split(" ", 1)[0]
    if body is not None:
        for name, info in body.model_fields.items():
            if name in found or name in action.omit:
                continue
            found[name] = _field_type(info, decides(info, method, action.kind))
            if choices := action.allowed.get(name):
                found[name] = (Annotated[str, _one_of(choices)], empty)
    found |= reached(action, route, found)
    return dict(sorted(found.items(), key=lambda item: item[1][1] is not empty))


def shown(value: Any, rows: Rows, keep: frozenset[str], name: str = "") -> Any:
    """Only the named fields, at any depth, with a phone number or address inside a text hidden."""
    if isinstance(value, dict):
        return {
            k: shown(v, rows, keep, f"{name}.{k}".strip(".")) for k, v in value.items() if k in keep
        }
    if isinstance(value, list):
        return [shown(v, rows, keep, name) for v in rows.cut(name or "items", value)]
    if isinstance(value, str):
        text = MOBILE.sub("[phone]", EMAIL.sub("[email]", value))
        return text if len(text) <= MOST_TEXT else text[:MOST_TEXT] + "…"
    return value


def fill(path: str, values: Mapping[str, Any]) -> str:
    def one(match: re.Match[str]) -> str:
        value = values.get(match[1])
        if not isinstance(value, str) or not re.fullmatch(IDENTIFIER, value):
            raise ToolError("validation-error", f"{match[1]} is needed")
        return quote(value, safe="")

    return PATH_PART.sub(one, path)


def _names(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {n for v in value.values() for n in _names(v)}
    return {n for v in value for n in _names(v)} if isinstance(value, list) else set()


def prepare(action: Action, values: dict[str, Any]) -> Call:
    method, path = action.route.split(" ", 1)
    target = fill(path, values)
    # Optional review and current-record links can use different fields. Refuse
    # malformed references before fetching a version, asking for approval or writing.
    for name in PATH_PART.findall(action.page + action.check):
        if name in values:
            fill("{" + name + "}", values)
    route = api_routes()[action.route]
    plain = TypeAdapter(Any)
    query = {}
    for name in action.query:
        spoken = query_name(route, name)
        if spoken in values:
            query[spoken] = plain.dump_python(values[spoken], mode="json")
    names = inspect.signature(route.endpoint).parameters
    if "limit" in names:
        ceiling = MOST_ROWS if "cursor" in names else MOST_ASKED
        query["limit"] = min(ceiling, query.get("limit", ceiling))
    if "rows_from" in names and values.get("rows_from") is not None:
        query["rows_from"] = values["rows_from"]
    if "cursor" in names and values.get("cursor"):
        query["cursor"] = values["cursor"]
    model, body = body_type(route), None
    if model is not None:
        given = {
            k: v for k, v in values.items() if k in model.model_fields and k not in action.omit
        }
        body = plain.dump_python(given, mode="json", exclude_unset=True)
        if barred := _names(body) & set(action.omit):
            raise ToolError(
                "validation-error", f"{', '.join(sorted(barred))} can only be changed on the page"
            )
        if missing := left_out(model, body, method, action.kind, action.omit):
            raise ToolError("validation-error", missing)
        try:
            model.model_validate(body)
        except ValidationError as exc:
            wrong = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())
            raise ToolError("validation-error", wrong[:800]) from exc
    return Call(method, target, query, body, "if_match" in names)


async def request(
    app: Any, call: Call, headers: Mapping[str, str], tag: str | None = None
) -> httpx.Response:
    """The route itself, inside this process, with the caller's own token."""
    sent = {**headers, "If-Match": tag} if tag else dict(headers)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://moaref") as client:
        return await client.request(
            call.method,
            f"/v1{call.path}",
            params=call.query,
            json=call.body,
            headers=sent,
            timeout=60,
        )


def refused(res: httpx.Response) -> ToolError:
    try:
        data = res.json()
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    slug = str(data.get("type") or "error").rsplit("/", 1)[-1]
    text = str(data.get("detail") or data.get("title") or "Moaref could not do this")
    if errors := data.get("errors"):
        text = f"{text}: {str(errors)[:600]}"
    return ToolError(slug, f"{text}. Nothing was changed.")


async def current_tag(app: Any, call: Call, headers: Mapping[str, str]) -> str | None:
    """The version the change is made on, so a later edit by someone else is not overwritten."""
    if not call.tagged:
        return None
    res = await request(app, Call("GET", call.path, {}, None, False), headers)
    if not res.is_success:
        raise refused(res)
    tag: str | None = res.headers.get("etag")
    return tag


def _headers(principal: Any) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {principal.token}",
        "X-Resana-Org": principal.org_id or "",
    }


def _page(path: str) -> str:
    return f"{str(get_settings().web_origin).rstrip('/')}{path}"


async def _seen(deps: ToolDeps, path: str, headers: Mapping[str, str]) -> None:
    res = await request(deps.app, Call("GET", path, {}, None, False), headers)
    if not res.is_success:
        raise refused(res)


async def person_step(
    deps: ToolDeps, ctx: Context, step: str, record_id: str | None
) -> dict[str, Any]:
    """The page where a person does ``step``. Nothing is changed or prepared."""
    from moaref_api.mcp.catalog import STEPS
    from moaref_api.mcp.tools import _tool

    async with _tool(ctx, deps, "open_person_step") as call:
        if step not in STEPS:
            raise ToolError("validation-error", "step is one of: " + ", ".join(STEPS))
        page, check = STEPS[step]
        values = {"record_id": record_id}
        path = fill(page, values)
        if check:
            await _seen(deps, fill(check, values), _headers(call.principal))
        return call.answer(
            {
                "status": "requires_human",
                "step": step,
                "page": _page(path),
                "note": "Nothing was changed. The person does this step on the page.",
            }
        )


async def _allowed(deps: ToolDeps, principal: Any, action: Action) -> None:
    """The route's own levels, before a person is asked about something the caller may not do."""
    from moaref_api.mcp.tools import _actor

    levels = rule_of(api_routes()[action.route])["levels"]
    async with tenant_session(deps.sessionmaker, str(principal.org_id)) as session:
        await _actor(session, deps, principal, *levels)


async def run_action(
    action: Action, deps: ToolDeps, ctx: Context, values: dict[str, Any]
) -> dict[str, Any]:
    from moaref_api.mcp.tools import _tool

    given = {k: v for k, v in values.items() if v is not None}
    async with _tool(ctx, deps, action.name) as call:
        principal = call.principal
        sent = prepare(action, given)
        page = ""
        if action.page and all(given.get(name) for name in PATH_PART.findall(action.page)):
            page = _page(fill(action.page, given))
        headers = _headers(principal)
        cleared = Clearance()
        authority = Authority(action.kind)
        name = f"moaref.{action.name}"
        facts = {part: given[part] for part in PATH_PART.findall(action.route)}
        if authority is not Authority.READ:
            await _allowed(deps, principal, action)
            if action.check:
                await _seen(deps, fill(action.check, given), headers)
            answer = await gate(
                deps,
                principal,
                authority=authority,
                action=name,
                proposal=Proposal(
                    fixed={**facts, **(sent.body or {})},
                    title=action.asks[0],
                    summary={"fa": action.asks[0], "en": action.asks[1]},
                ),
            )
            if not isinstance(answer, Clearance):
                return call.answer(answer)
            cleared = answer
        try:
            tag = await current_tag(deps.app, sent, headers)
            res = await request(deps.app, sent, headers, tag=tag)
            if not res.is_success:
                raise refused(res)
        except ToolError as exc:
            await settle(
                deps,
                principal,
                authority=authority,
                action=name,
                clearance=cleared,
                ok=False,
                input=facts,
                output={"error": exc.slug},
            )
            raise
        await settle(
            deps,
            principal,
            authority=authority,
            action=name,
            clearance=cleared,
            ok=True,
            input=facts,
            output=facts,
        )
        keep = frozenset(action.keep)
        if authority is not Authority.READ:
            keep |= CHANGED
        out = answered(res, sent, given.get("rows_from"), lambda raw, rows: shown(raw, rows, keep))
        if authority is not Authority.READ:
            out = {"status": "done", "action": action.name, "result": out}
            if action.undo:
                out["undo"] = action.undo
        if page:
            out["page"] = page
        return call.answer(out)


def register(server: MCPServer[Any], deps: ToolDeps, action: Action) -> None:
    from moaref_api.mcp.tools import _tool_meta

    async def handler(ctx: Context, **values: Any) -> dict[str, Any]:
        return await run_action(action, deps, ctx, values)

    signature = inspect.Signature(
        [
            inspect.Parameter("ctx", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=Context),
            *(
                inspect.Parameter(
                    name, inspect.Parameter.KEYWORD_ONLY, annotation=kind, default=default
                )
                for name, (kind, default) in parameters(action).items()
            ),
        ],
        return_annotation=dict[str, Any],
    )
    handler.__name__ = action.name
    handler.__annotations__ = {
        **{p.name: p.annotation for p in signature.parameters.values()},
        "return": dict[str, Any],
    }
    handler.__dict__["__signature__"] = signature
    server.tool(
        **_tool_meta(
            action.name,
            action.title,
            action.description,
            idempotent=not action.route.startswith("POST "),
        )
    )(handler)
