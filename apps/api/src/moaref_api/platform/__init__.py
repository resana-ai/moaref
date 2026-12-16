"""Resana Core Platform API (https://core.resana.ai/platform/v1): the only way this product reaches
identity, organisations/authorisation, consent, comms, files, documents, billing and agents.

``get_platform`` returns the app-wide :class:`~moaref_api.platform.http.HttpPlatform`; dev, compose,
tests and e2e run the real Resana Core v2 vendored in ``platform/core``.
"""

from typing import Any, Protocol

from fastapi import Request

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


class JobNotOpen(Exception):  # noqa: N818 - a state of the job, not a bug
    """Core refused an application (409 ``job_not_open``): the job is not published on Resana's
    board, or the product that published it is no longer installed in the organisation."""


class Platform(Protocol):
    async def product_token(self, audience: str, scope: str) -> str: ...
    async def authz_check(
        self, *, subject: str, relation: str, object: str, fresh: bool = False
    ) -> bool: ...
    async def authz_write(self, *, subject: str, relation: str, object: str) -> None: ...
    async def authz_delete(self, *, subject: str, relation: str, object: str) -> None: ...
    async def get_user(self, user_id: str) -> PlatformUser: ...
    async def get_org(self, org_id: str) -> OrgRef: ...
    async def org_members(self, org_id: str) -> list[OrgMember]: ...
    async def send_otp(self, *, destination: str, purpose: str, binding: str) -> OtpChallenge: ...
    async def verify_otp(self, *, otp_id: str, code: str) -> str | None: ...
    async def notify(self, notification: Notification) -> str: ...
    # the organisation's bot: connected by a person at Core, replies and button answers through it
    async def connect_bot(
        self, *, user_token: str, org_id: str, provider: str, bot_token: str
    ) -> dict[str, Any]: ...
    async def disconnect_bot(self, *, user_token: str, org_id: str, connection_id: str) -> None: ...
    async def ping_hook(self, *, user_token: str, org_id: str) -> dict[str, Any]: ...
    async def hook_ping(self, *, user_token: str, org_id: str, ping_id: str) -> dict[str, Any]: ...
    async def bot_reply(
        self,
        *,
        org_id: str,
        connection_id: str,
        update_id: int,
        text: str,
        buttons: list[list[dict[str, str]]] | None,
        key: str,
    ) -> dict[str, Any]: ...
    async def answer_callback(
        self, *, org_id: str, connection_id: str, callback_query_id: str
    ) -> None: ...
    async def create_upload(
        self, *, filename: str, content_type: str, size: int, purpose: str, org_id: str | None
    ) -> Upload: ...
    async def upload_bytes(
        self, *, content: bytes, filename: str, content_type: str, purpose: str, org_id: str | None
    ) -> str: ...
    async def file_text(self, file_id: str) -> str: ...
    async def register_prompt(self, prompt_id: str, spec: dict[str, Any]) -> dict[str, Any]: ...
    async def run_prompt(
        self, *, prompt_id: str, input: dict[str, Any], locale: str, org_id: str
    ) -> dict[str, Any]: ...
    async def file_url(self, file_id: str, *, ttl_seconds: int = 60) -> str: ...
    async def delete_file(self, file_id: str) -> None: ...
    async def parse_document(
        self, *, file_id: str, kind: str, retain: bool = True
    ) -> dict[str, Any]: ...
    async def create_grant(
        self, *, subject: str, audience: str, purpose: str, data: list[str], key: str
    ) -> str: ...
    async def revoke_grant(self, grant_id: str) -> None: ...
    async def get_job(self, job_id: str) -> dict[str, Any] | None: ...
    async def create_application(
        self, *, org_id: str, job_ref: str, candidate_user_id: str, grant_id: str, source: str
    ) -> str: ...
    async def report_dsr_result(
        self,
        *,
        dsr_id: str,
        status: str,
        summary: dict[str, Any] | None = None,
        export_file_id: str | None = None,
    ) -> None: ...
    async def entitlements(self, org_id: str) -> Entitlements: ...
    async def report_usage(
        self, *, org_id: str, metric: str, quantity: int, idempotency_key: str
    ) -> None: ...
    # agents: may this agent act now, ask the person, keep their answer, count what it did
    async def policy_check(
        self,
        *,
        agent: str,
        on_behalf_of: str,
        action: str,
        org_id: str | None,
        arguments: dict[str, Any],
        run_id: str | None,
    ) -> PolicyCheck: ...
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
    ) -> dict[str, Any]: ...
    async def get_approval(self, approval_id: str, org_id: str) -> dict[str, Any] | None: ...
    async def approval_outcome(
        self, *, approval_id: str, org_id: str, status: str, result: dict[str, Any]
    ) -> None: ...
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
    ) -> None: ...
    # customer webhooks of public events, managed by Core ``integrations`` (secrets stay there)
    async def webhook_subscriptions(self, org_id: str) -> list[dict[str, Any]]: ...
    async def create_webhook_subscription(
        self, *, org_id: str, url: str, events: list[str], description: str | None
    ) -> dict[str, Any]: ...
    async def update_webhook_subscription(
        self, *, org_id: str, subscription_id: str, changes: dict[str, Any]
    ) -> dict[str, Any]: ...
    async def delete_webhook_subscription(self, *, org_id: str, subscription_id: str) -> None: ...
    async def test_webhook_subscription(
        self, *, org_id: str, subscription_id: str
    ) -> dict[str, Any]: ...
    async def rotate_webhook_secret(self, *, org_id: str, subscription_id: str) -> str: ...
    async def webhook_deliveries(
        self, *, org_id: str, subscription_id: str
    ) -> list[dict[str, Any]]: ...
    async def integration_call(
        self,
        *,
        org_id: str,
        provider: str,
        action: str,
        arguments: dict[str, Any],
        idempotency_key: str | None = None,
        user_id: str | None = None,
    ) -> dict[str, Any] | None: ...
    async def aclose(self) -> None: ...


def get_platform(request: Request) -> Platform:
    platform: Platform = request.app.state.platform
    return platform


__all__ = ["Platform", "get_platform"]
