"""HTTP client for the Core Platform API: client-credentials auth, timeouts, bounded retries."""

import time
import uuid
from typing import Any

import anyio
import httpx
import structlog

from moaref_api.errors import Problem
from moaref_api.platform import JobNotOpen
from moaref_api.platform.models import (
    Entitlements,
    Notification,
    OrgMember,
    OrgRef,
    OtpChallenge,
    PlatformUser,
    PolicyCheck,
    Upload,
)
from moaref_api.platform.paths import seg
from moaref_api.platform.topics import topic_of
from moaref_api.settings import Settings

log = structlog.get_logger()

_RETRYABLE = {502, 503, 504}
# a drafted text is worth this long to someone waiting on it; then the ready-made text is shown
AI_TIMEOUT_SECONDS = 45.0


def _problem_code(response: httpx.Response | None) -> str | None:
    """The ``code`` of Core's problem+json answer (never its detail, which may quote input)."""
    if response is None:
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    if body.get("code"):
        return str(body["code"])[:60]
    detail = body.get("detail")
    if isinstance(detail, list):  # request validation: name the fields, not their values
        return "invalid:" + ",".join(
            ".".join(str(part) for part in item.get("loc", [])) for item in detail[:5]
        )
    return None


def _topic(notification: Notification) -> dict[str, str]:
    """The topic a person's own choices in Core go by; only a person with an account has any."""
    topic = topic_of(notification.template) if notification.recipient.user_id else None
    return {"topic": topic} if topic else {}


class UpstreamProblem(Problem):
    """Core refused a call or could not be reached: 503 for Moaref's callers, with Core's own
    status and problem code kept for the few that act on them (imports, the AI drafts)."""

    def __init__(self, status: int | None, code: str | None) -> None:
        super().__init__(503, "upstream-unavailable", "Resana Core is unavailable")
        self.upstream_status, self.upstream_code = status, code


_BOT_PROBLEMS = {
    "CORE_BOT_IN_USE": (409, "bot-in-use", "Another connection already takes this bot's updates"),
    "CORE_RATE_LIMITED": (429, "rate-limited", "Too many requests"),
}
_BOT_TOKEN_REFUSED = (422, "bot-token-invalid", "The messenger refused the bot token")
_NOT_A_MANAGER = (403, "forbidden", "Only the organisation's owner or admins connect a bot")


def _bot_problem(exc: UpstreamProblem) -> Problem:
    """Core's answers about the bot that the person can act on; anything else stays a 503."""
    code = exc.upstream_code or ""
    if exc.upstream_status == 422 and code.startswith("CORE_CONNECTION_"):
        return Problem(*_BOT_TOKEN_REFUSED)  # the messenger's getMe refused the token
    if exc.upstream_status == 403:
        return Problem(*_NOT_A_MANAGER)
    known = _BOT_PROBLEMS.get(code)
    return Problem(*known) if known else exc


class HttpPlatform:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._http = httpx.AsyncClient(
            base_url=str(settings.platform_api_url).rstrip("/"),
            timeout=settings.platform_timeout_seconds,
            headers={"User-Agent": "moaref-api"},
        )
        self._token: str | None = None
        self._token_expires = 0.0
        self._product_tokens: dict[tuple[str, str], tuple[str, float]] = {}
        self._lock = anyio.Lock()
        # membership and relation answers change rarely: cache them briefly per pod (handbook §6.5)
        self._authz_cache: dict[tuple[str, str, str], tuple[bool, float]] = {}

    async def _service_token(self) -> str:
        async with self._lock:
            if self._token and time.monotonic() < self._token_expires - 60:
                return self._token
            token_url = self._settings.platform_token_url
            if token_url is None:
                raise Problem(
                    503, "upstream-unavailable", "Resana Core is unavailable", detail="no token url"
                )
            response = await self._http.post(
                str(token_url),
                data={"grant_type": "client_credentials", "scope": "platform"},
                auth=(
                    self._settings.platform_client_id,
                    self._settings.platform_client_secret.get_secret_value(),
                ),
            )
            response.raise_for_status()
            body = response.json()
            self._token = str(body["access_token"])
            self._token_expires = time.monotonic() + float(body.get("expires_in", 300))
            return self._token

    async def product_token(self, audience: str, scope: str) -> str:
        """A token for another product's API (Core contract, "One product calling another
        product's API"): ``client_credentials`` naming the target as ``audience``; its manifest
        decides which of its scopes Moaref may have. Cached until a minute before it expires."""
        async with self._lock:
            cached = self._product_tokens.get((audience, scope))
            if cached and time.monotonic() < cached[1] - 60:
                return cached[0]
            token_url = self._settings.platform_token_url
            if token_url is None:
                raise Problem(
                    503, "upstream-unavailable", "Resana Core is unavailable", detail="no token url"
                )
            response = await self._http.post(
                str(token_url),
                data={"grant_type": "client_credentials", "scope": scope, "audience": audience},
                auth=(
                    self._settings.platform_client_id,
                    self._settings.platform_client_secret.get_secret_value(),
                ),
            )
            if response.status_code >= 400:
                log.warning("product_token_refused", audience=audience, status=response.status_code)
                raise UpstreamProblem(response.status_code, _problem_code(response))
            body = response.json()
            token = str(body["access_token"])
            self._product_tokens[(audience, scope)] = (
                token,
                time.monotonic() + float(body.get("expires_in", 300)),
            )
            return token

    async def _call(
        self,
        method: str,
        path: str,
        *,
        idempotent: bool | None = None,
        text: bool = False,
        token: str | None = None,
        **kwargs: Any,
    ) -> Any:
        """``token``: a person's own access token, for what Core lets only a person do (connect
        or disconnect the organisation's bot); Moaref's service token otherwise."""
        retries = (
            2
            if (idempotent if idempotent is not None else method in {"GET", "PUT", "DELETE"})
            else 0
        )
        extra_headers = kwargs.pop("headers", {})
        for attempt in range(retries + 1):
            try:
                headers = {
                    "Authorization": f"Bearer {token or await self._service_token()}",
                    **extra_headers,
                }
                response = await self._http.request(method, path, headers=headers, **kwargs)
                if response.status_code in _RETRYABLE and attempt < retries:
                    await anyio.sleep(0.2 * 2**attempt)
                    continue
                if response.status_code == 404:
                    raise Problem(404, "not-found", "Not found")
                if _problem_code(response) == "CORE_ORG_NOT_INSTALLED":
                    # the organisation uninstalled Moaref (or never installed it) at Core
                    raise Problem(403, "org-not-installed", "Moaref is not installed here")
                response.raise_for_status()
                if text:
                    return response.content.decode("utf-8")
                return response.json() if response.content else None
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                if attempt < retries and isinstance(exc, httpx.TransportError):
                    await anyio.sleep(0.2 * 2**attempt)
                    continue
                answer = exc.response if isinstance(exc, httpx.HTTPStatusError) else None
                status, code = (
                    (answer.status_code if answer is not None else None),
                    _problem_code(answer),
                )
                log.warning(
                    "platform_call_failed",
                    path=path,
                    error=type(exc).__name__,
                    status=status,
                    code=code,
                )
                raise UpstreamProblem(status, code) from exc
        raise AssertionError("unreachable")  # pragma: no cover

    async def authz_check(
        self, *, subject: str, relation: str, object: str, fresh: bool = False
    ) -> bool:
        key = (subject, relation, object)
        if fresh:
            self._authz_cache.pop(key, None)
        cached = self._authz_cache.get(key)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        body = await self._call(
            "POST",
            "/authz/check",
            idempotent=True,
            json={"subject": subject, "relation": relation, "object": object},
        )
        allowed = bool(body["allowed"])
        self._authz_cache[key] = (allowed, time.monotonic() + self._settings.authz_cache_seconds)
        if len(self._authz_cache) > 10_000:
            self._authz_cache.clear()
        return allowed

    async def authz_write(self, *, subject: str, relation: str, object: str) -> None:
        self._authz_cache.pop((subject, relation, object), None)
        await self._call(
            "POST",
            "/authz/relations",
            idempotent=True,
            json={"subject": subject, "relation": relation, "object": object},
        )

    async def authz_delete(self, *, subject: str, relation: str, object: str) -> None:
        self._authz_cache.pop((subject, relation, object), None)
        await self._call(
            "DELETE",
            "/authz/relations",
            json={"subject": subject, "relation": relation, "object": object},
        )

    async def get_user(self, user_id: str) -> PlatformUser:
        body = await self._call("GET", f"/users/{seg(user_id)}")
        # anyone can type a number into their Core profile; only a verified one is theirs
        if not body.get("phone_verified"):
            body = {**body, "phone": None}
        return PlatformUser.model_validate(body)

    async def get_org(self, org_id: str) -> OrgRef:
        return OrgRef.model_validate(await self._call("GET", f"/orgs/{seg(org_id)}"))

    async def org_members(self, org_id: str) -> list[OrgMember]:
        body = await self._call("GET", f"/orgs/{seg(org_id)}/members")
        return [OrgMember.model_validate(m) for m in body["items"]]

    async def send_otp(self, *, destination: str, purpose: str, binding: str) -> OtpChallenge:
        body = await self._call(
            "POST",
            "/otp",
            json={"destination": destination, "purpose": purpose, "binding": binding},
        )
        return OtpChallenge.model_validate(body)

    async def verify_otp(self, *, otp_id: str, code: str) -> str | None:
        body = await self._call(
            "POST", f"/otp/{seg(otp_id)}/verify", idempotent=True, json={"code": code}
        )
        return body.get("step_up_token") if body and body.get("verified") else None

    async def notify(self, notification: Notification) -> str:
        # Core needs a key for every send; a one-off notice without one gets a fresh key
        key = notification.idempotency_key
        unset = {"connection_id"} if notification.connection_id is None else set()
        body = await self._call(
            "POST",
            "/notifications",
            idempotent=key is not None,
            headers={"Idempotency-Key": key or f"once:{uuid.uuid4()}"},
            json=notification.model_dump(mode="json", exclude={"idempotency_key", *unset})
            | _topic(notification),
        )
        return str(body["id"])

    # --- the organisation's bot (Core connections, kind messenger_bot) ---------------------

    async def connect_bot(
        self, *, user_token: str, org_id: str, provider: str, bot_token: str
    ) -> dict[str, Any]:
        """Connect the organisation's bot as the person (an owner or admin of it at Core); Core
        checks the token with ``getMe``, keeps it and sends the bot's updates to Moaref's hook."""
        try:
            body: dict[str, Any] = await self._call(
                "POST",
                "/connections",
                token=user_token,
                headers={"X-Resana-Org": org_id},
                json={"provider": provider, "bot_token": bot_token, "kind": "messenger_bot"},
            )
        except UpstreamProblem as exc:
            raise _bot_problem(exc) from exc
        return body

    async def disconnect_bot(self, *, user_token: str, org_id: str, connection_id: str) -> None:
        try:
            await self._call(
                "DELETE",
                f"/connections/{seg(connection_id)}",
                token=user_token,
                headers={"X-Resana-Org": org_id},
            )
        except UpstreamProblem as exc:
            raise _bot_problem(exc) from exc

    async def ping_hook(self, *, user_token: str, org_id: str) -> dict[str, Any]:
        """Core's test delivery to Moaref's bot hook (``{type: ping}``, signed like an update)."""
        try:
            body: dict[str, Any] = await self._call(
                "POST",
                "/messenger/hook/ping",
                token=user_token,
                headers={"X-Resana-Org": org_id},
                json={"product": "moaref"},
            )
        except UpstreamProblem as exc:
            raise _bot_problem(exc) from exc
        return body

    async def hook_ping(self, *, user_token: str, org_id: str, ping_id: str) -> dict[str, Any]:
        body: dict[str, Any] = await self._call(
            "GET",
            f"/messenger/hook/pings/{seg(ping_id)}",
            token=user_token,
            headers={"X-Resana-Org": org_id},
        )
        return body

    async def bot_reply(
        self,
        *,
        org_id: str,
        connection_id: str,
        update_id: int,
        text: str,
        buttons: list[list[dict[str, str]]] | None,
        key: str,
    ) -> dict[str, Any]:
        """Reply to the chat of a delivered update through the bot; Core queues and sends it."""
        body: dict[str, Any] = await self._call(
            "POST",
            f"/connectors/{seg(connection_id)}/replies",
            idempotent=True,
            headers={"Idempotency-Key": key, "X-Resana-Org": org_id},
            json={
                "org_id": org_id,
                "update_id": update_id,
                "text": text,
                **({"buttons": buttons} if buttons else {}),
            },
        )
        return body

    async def answer_callback(
        self, *, org_id: str, connection_id: str, callback_query_id: str
    ) -> None:
        """Stop the spinner of a pressed button (Telegram expects an answer within seconds)."""
        await self._call(
            "POST",
            f"/connectors/{seg(connection_id)}/callback-answers",
            idempotent=True,
            headers={"X-Resana-Org": org_id},
            json={"org_id": org_id, "callback_query_id": callback_query_id},
        )

    async def create_upload(
        self, *, filename: str, content_type: str, size: int, purpose: str, org_id: str | None
    ) -> Upload:
        """An upload ticket for a person's browser (``upload_url`` on Core's public origin)."""
        return await self._upload_ticket(
            filename=filename, content_type=content_type, size=size, purpose=purpose, org_id=org_id
        )

    async def _upload_ticket(
        self,
        *,
        filename: str,
        content_type: str,
        size: int,
        purpose: str,
        org_id: str | None,
        audience: str = "browser",
    ) -> Upload:
        body = await self._call(
            "POST",
            "/files",
            params={"for": audience},
            json={
                "filename": filename,
                "content_type": content_type,
                "size": size,
                "purpose": purpose,
                "org_id": org_id,
            },
        )
        return Upload.model_validate(body)

    async def upload_bytes(
        self, *, content: bytes, filename: str, content_type: str, purpose: str, org_id: str | None
    ) -> str:
        """Moaref's own file (an export, an error report): ``for=service`` puts the ticket on Core's
        internal origin (``core:8080`` in compose), which this server reaches."""
        upload = await self._upload_ticket(
            filename=filename,
            content_type=content_type,
            size=len(content),
            purpose=purpose,
            org_id=org_id,
            audience="service",
        )
        response = await self._http.put(
            upload.upload_url,
            content=content,
            headers={"Content-Type": content_type},
        )
        response.raise_for_status()
        return upload.file_id

    # --- AI layer: registered prompts (Core masks, routes, budgets and checks the schema) -------

    async def register_prompt(self, prompt_id: str, spec: dict[str, Any]) -> dict[str, Any]:
        namespace = "prompts/moaref/"
        if not prompt_id.startswith(namespace):
            raise Problem(404, "not-found", "Not found")
        name = prompt_id.removeprefix(namespace)
        body: dict[str, Any] = await self._call(
            "PUT", f"/ai/prompts/prompts/moaref/{seg(name)}", json=spec
        )
        return body

    async def run_prompt(
        self, *, prompt_id: str, input: dict[str, Any], locale: str, org_id: str
    ) -> dict[str, Any]:
        """One model call for the org whose AI budget pays; never retried (each try costs)."""
        body: dict[str, Any] = await self._call(
            "POST",
            "/ai/chat/completions",
            idempotent=False,
            json={
                "prompt_id": prompt_id,
                "input": input,
                "locale": locale,
                "org_id": org_id,
                "timeout_seconds": AI_TIMEOUT_SECONDS - 5,
            },
            timeout=AI_TIMEOUT_SECONDS,
        )
        return body

    async def file_text(self, file_id: str) -> str:
        """A CSV or text file as UTF-8 (``GET /files/{id}/text``): Core decodes it from what it was
        uploaded in (Excel's UTF-8 with a BOM, Windows-1256 or UTF-16). ValueError when the file
        is not text."""
        try:
            content: str = await self._call("GET", f"/files/{seg(file_id)}/text", text=True)
        except UpstreamProblem as exc:
            if exc.upstream_status == 415:
                raise ValueError("the file is not a CSV or text file") from exc
            raise
        return content

    async def file_url(self, file_id: str, *, ttl_seconds: int = 60) -> str:
        ttl = max(ttl_seconds, 30)  # Core's shortest signed link
        body = await self._call("GET", f"/files/{seg(file_id)}/url", params={"ttl": ttl})
        return str(body["url"])

    async def delete_file(self, file_id: str) -> None:
        # Only an upstream 404 establishes that a valid reference is already gone.
        path = f"/files/{seg(file_id)}"
        try:
            await self._call("DELETE", path)
        except Problem as exc:
            if exc.status != 404:  # already gone (deleted by Core or an earlier attempt)
                raise

    async def parse_document(
        self, *, file_id: str, kind: str, retain: bool = True
    ) -> dict[str, Any]:
        body: dict[str, Any] = await self._call(
            "POST",
            "/documents/parse",
            idempotent=True,
            json={"file_id": file_id, "kind": kind, "retain": retain},
        )
        return body

    async def create_grant(
        self, *, subject: str, audience: str, purpose: str, data: list[str], key: str
    ) -> str:
        body = await self._call(
            "POST",
            "/grants",
            idempotent=True,
            headers={"Idempotency-Key": key},
            json={
                "subject": subject,
                "audience": audience,
                "org_id": audience.removeprefix("org:"),  # the organisation the grant is for
                "purpose": purpose,
                "data": data,
            },
        )
        return str(body.get("grant_id") or body["id"])

    async def revoke_grant(self, grant_id: str) -> None:
        await self._call("DELETE", f"/grants/{seg(grant_id)}")

    async def get_job(self, job_id: str) -> dict[str, Any] | None:
        """A job on Resana's board (``GET /jobs/{id}``): its public fields while it is open
        there, None once it is not."""
        path = f"/jobs/{seg(job_id)}"
        try:
            job: dict[str, Any] = await self._call("GET", path)
        except Problem as exc:
            if exc.status == 404:
                return None
            raise
        return job

    async def create_application(
        self, *, org_id: str, job_ref: str, candidate_user_id: str, grant_id: str, source: str
    ) -> str:
        try:
            body = await self._call(
                "POST",
                "/applications",
                idempotent=True,
                headers={"Idempotency-Key": f"{grant_id}:{job_ref}"},
                json={
                    "org_id": org_id,
                    "job_id": job_ref,
                    "candidate_user_id": candidate_user_id,
                    "grant_id": grant_id,
                    "source": source,
                },
            )
        except UpstreamProblem as exc:
            if (exc.upstream_status, exc.upstream_code) == (409, "CORE_JOB_NOT_OPEN"):
                raise JobNotOpen(job_ref) from exc
            raise
        return str(body["id"])

    async def report_dsr_result(
        self,
        *,
        dsr_id: str,
        status: str,
        summary: dict[str, Any] | None = None,
        export_file_id: str | None = None,
    ) -> None:
        """Answer Core's data-subject request: counts only, never anything personal."""
        await self._call(
            "POST",
            f"/dsr/{seg(dsr_id)}/result",
            idempotent=True,
            json={"status": status, "summary": summary or {}, "export_file_id": export_file_id},
        )

    async def entitlements(self, org_id: str) -> Entitlements:
        return Entitlements.model_validate(
            await self._call("GET", "/entitlements", params={"org_id": org_id})
        )

    async def report_usage(
        self, *, org_id: str, metric: str, quantity: int, idempotency_key: str
    ) -> None:
        await self._call(
            "POST",
            "/usage",
            idempotent=True,
            headers={"Idempotency-Key": idempotency_key},
            json={"org_id": org_id, "metric": metric, "quantity": quantity},
        )

    async def policy_check(
        self,
        *,
        agent: str,
        on_behalf_of: str,
        action: str,
        org_id: str | None,
        arguments: dict[str, Any],
        run_id: str | None,
    ) -> PolicyCheck:
        """``arguments``: the content a person's yes must have been given for."""
        body = await self._call(
            "POST",
            "/policies/check",
            # not retried: an approval's one-shot grant is used up by the check that sees it
            idempotent=False,
            json={
                "agent": agent,
                "subject": on_behalf_of,
                "action": action,
                "org_id": org_id,
                "arguments": arguments,
                "run_id": run_id,
            },
        )
        return PolicyCheck.model_validate(body)

    async def request_approval(
        self,
        *,
        agent: str,
        on_behalf_of: str,
        action: str,
        payload: dict[str, Any],
        org_id: str | None,
        key: str,
        title: str | None = None,
        summary: dict[str, str] | None = None,
        editable: list[str] | None = None,
    ) -> dict[str, Any]:
        """The approval request (``id``, ``status``); the same key returns the same request."""
        body: dict[str, Any] = await self._call(
            "POST",
            "/approvals",
            idempotent=True,
            headers={"Idempotency-Key": key},
            json={
                "agent": agent,
                "subject": on_behalf_of,
                "action": action,
                "kind": "tool_call",
                "payload": payload,
                "org_id": org_id,
                "title": title,
                "summary": summary,
                "editable": editable or [],
            },
        )
        return body

    async def get_approval(self, approval_id: str, org_id: str) -> dict[str, Any] | None:
        """Moaref's own approval request, or ``None`` when it is not Moaref's (Core's gateway
        asked the person itself)."""
        path = f"/approvals/{seg(approval_id)}"
        try:
            body: dict[str, Any] = await self._call("GET", path, headers={"X-Resana-Org": org_id})
        except Problem as exc:
            if exc.status == 404:
                return None
            raise
        return body

    async def approval_outcome(
        self, *, approval_id: str, org_id: str, status: str, result: dict[str, Any]
    ) -> None:
        await self._call(
            "PUT",
            f"/approvals/{seg(approval_id)}/outcome",
            headers={"X-Resana-Org": org_id},
            json={"status": status, "result": result},
        )

    async def record_agent_action(
        self,
        *,
        org_id: str,
        agent: str,
        action: str,
        on_behalf_of: str,
        run_id: str | None,
        approval_id: str | None,
        input: dict[str, Any],
        output: dict[str, Any],
    ) -> None:
        await self._call(
            "POST",
            "/agents/ledger",
            idempotent=False,
            json={
                "org_id": org_id,
                "agent": agent,
                "action": action,
                "on_behalf_of": on_behalf_of,
                "run_id": run_id,
                "approval_id": approval_id,
                "input": input,
                "output": output,
            },
        )

    async def webhook_subscriptions(self, org_id: str) -> list[dict[str, Any]]:
        body = await self._call("GET", "/webhook-subscriptions", params={"org_id": org_id})
        return list(body.get("items", []))

    async def _write_webhook(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            body: dict[str, Any] = await self._call(method, path, **kwargs)
        except UpstreamProblem as exc:
            if exc.upstream_status == 422:
                raise Problem(
                    422,
                    "validation-error",
                    "Invalid input",
                    detail="Check the webhook URL and select events published by Moaref.",
                ) from exc
            raise
        return body

    async def create_webhook_subscription(
        self, *, org_id: str, url: str, events: list[str], description: str | None
    ) -> dict[str, Any]:
        return await self._write_webhook(
            "POST",
            "/webhook-subscriptions",
            json={
                "org_id": org_id,
                "product": "moaref",
                "url": url,
                "events": events,
                "description": description,
            },
        )

    async def update_webhook_subscription(
        self, *, org_id: str, subscription_id: str, changes: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._write_webhook(
            "PATCH",
            f"/webhook-subscriptions/{seg(subscription_id)}",
            params={"org_id": org_id},
            json=changes,
        )

    async def delete_webhook_subscription(self, *, org_id: str, subscription_id: str) -> None:
        await self._call(
            "DELETE", f"/webhook-subscriptions/{seg(subscription_id)}", params={"org_id": org_id}
        )

    async def test_webhook_subscription(
        self, *, org_id: str, subscription_id: str
    ) -> dict[str, Any]:
        body: dict[str, Any] = await self._call(
            "POST",
            f"/webhook-subscriptions/{seg(subscription_id)}/test",
            params={"org_id": org_id},
            idempotent=False,
        )
        return body

    async def rotate_webhook_secret(self, *, org_id: str, subscription_id: str) -> str:
        body = await self._call(
            "POST",
            f"/webhook-subscriptions/{seg(subscription_id)}/rotate-secret",
            params={"org_id": org_id},
            idempotent=False,
        )
        return str(body["secret"])

    async def webhook_deliveries(
        self, *, org_id: str, subscription_id: str
    ) -> list[dict[str, Any]]:
        body = await self._call(
            "GET",
            f"/webhook-subscriptions/{seg(subscription_id)}/deliveries",
            params={"org_id": org_id},
        )
        return list(body.get("items", []))

    async def integration_call(
        self,
        *,
        org_id: str,
        provider: str,
        action: str,
        arguments: dict[str, Any],
        idempotency_key: str | None = None,
        user_id: str | None = None,
    ) -> dict[str, Any] | None:
        """One action of a service the organisation connected at Core (``POST
        /connectors/{provider}/{action}``, ``core.connectors:use``): v2 posts to the company's
        Telegram or Bale channel through its bot (``post``). ``user_id`` asks for that member's
        own account, which v2 does not offer. ``None`` when nothing is connected for it (404 or
        409): there is nothing to do and nothing went wrong."""
        headers = {"X-Resana-Org": org_id}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        body: dict[str, Any] = {"org_id": org_id, **arguments}
        if user_id:
            body.update(user_id=user_id, personal=True)
        try:
            response = await self._http.post(
                f"/connectors/{seg(provider)}/{seg(action)}",
                json=body,
                headers={"Authorization": f"Bearer {await self._service_token()}", **headers},
            )
        except httpx.HTTPError as exc:
            log.warning("integration_call_failed", provider=provider, error=type(exc).__name__)
            raise Problem(503, "upstream-unavailable", "Resana Core is unavailable") from exc
        if response.status_code in (404, 409):
            return None
        if response.status_code >= 400:
            log.warning(
                "integration_call_refused",
                provider=provider,
                action=action,
                status=response.status_code,
            )
            raise Problem(
                503, "upstream-unavailable", "Resana Core is unavailable", detail=provider
            )
        return dict(response.json())

    async def aclose(self) -> None:
        await self._http.aclose()
