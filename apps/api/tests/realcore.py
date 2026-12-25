"""A real Resana Core for the tests (no stand-ins): the vendored ``platform/core`` as a container
next to the tests' PostgreSQL, with Mailpit receiving its mail.

People are created the way they are in production: sign-up on Core's web pages, the code e-mailed
to them, an organisation, invitations accepted from the e-mailed link, and access tokens from the
OAuth authorization-code flow with PKCE for the ``moaref`` client. An agent is a client registered
dynamically (RFC 7591) that the person consents to, like an MCP client in an IDE; its tokens carry
Core's ``act`` claim. Moaref's own service account is ``moaref-api`` from
``deploy/resana/product.yaml``.
"""

import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
from testcontainers.core.container import DockerContainer
from testcontainers.core.network import Network

REPO = Path(__file__).resolve().parents[3]
CORE_SOURCE = REPO / "platform" / "core"
MIRROR = os.environ.get("MIRROR", "mirror.gcr.io")
MAILPIT_IMAGE = os.environ.get("TEST_MAILPIT_IMAGE", f"{MIRROR}/axllent/mailpit:v1.31")
REDPANDA_IMAGE = os.environ.get("TEST_REDPANDA_IMAGE", f"{MIRROR}/redpandadata/redpanda:v26.2.2")
PYTHON_IMAGE = os.environ.get("TEST_PYTHON_IMAGE", f"{MIRROR}/library/python:3.14-slim")
# Products whose manifests Core loads next to Moaref's (Core's own copies, vendored with it).
PEER_MANIFESTS = ("fori", "kadr", "pazira", "ahanroba")
WEB_REDIRECT = "http://localhost:3000/api/auth/callback"  # the moaref client in product.yaml
AGENT_REDIRECT = "http://127.0.0.1:8976/callback"  # loopback, as MCP clients register
PASSWORD = "a long passphrase for tests " + secrets.token_hex(4)
RECEIVER_PORT = 8090  # receiver.py: the customer's side of webhooks, on the test network
# where Core reaches Moaref's API (the manifest's MOAREF_API_URL): a port on the machine running
# the tests, seen from Core's container as host.docker.internal (conftest ``served``)
SERVED_PORT = int(os.environ.get("TEST_SERVED_PORT") or 0) or None
HOOK_URL = f"http://hooks:{RECEIVER_PORT}/moaref-hook"
SMS_DOMAIN = "sms.localhost"  # each SMS is a mail to <E.164 digits>@SMS_DOMAIN
SMS_WEBHOOK_SECRET = secrets.token_urlsafe(24)  # the carrier's callback secret
# Resana's own operations people sign up with these addresses (CORE_STAFF_EMAILS)
STAFF_EMAILS = {
    key: f"resana-{key.removeprefix('usr_')}.{secrets.token_hex(3)}@example.org"
    for key in ("usr_ops", "usr_ops2")
}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_http(url: str, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.3)
    raise RuntimeError(f"{url} did not answer")


def _wait_for_kafka(redpanda: DockerContainer) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        code, _ = redpanda.exec(["rpk", "cluster", "health", "--exit-when-healthy"])
        if code == 0:
            return
        time.sleep(1)
    raise RuntimeError("Redpanda did not become healthy")


def core_image() -> str:
    """The image of the vendored Core, tagged by the hash ``VENDOR.json`` records for the copy in
    the working tree (a re-vendored Core builds anew before it is committed); built once."""
    docker = shutil.which("docker") or "docker"
    vendored = json.loads((CORE_SOURCE / "VENDOR.json").read_text())["sha256"]
    tag = os.environ.get("TEST_CORE_IMAGE") or f"moaref/core:test-{vendored[:12]}"
    present = subprocess.run(  # noqa: S603 - fixed arguments
        [docker, "image", "inspect", tag], capture_output=True, check=False
    )
    if present.returncode != 0:
        command = [
            docker,
            "buildx",
            "build",
            "--load",
            "-f",
            str(CORE_SOURCE / "Dockerfile"),
            "--build-arg",
            f"MIRROR={MIRROR}",
            "-t",
            tag,
        ]
        ca = os.environ.get("BUILD_CA_FILE")
        if ca:
            command += ["--secret", f"id=ca,src={ca}"]
        subprocess.run([*command, str(CORE_SOURCE)], check=True)  # noqa: S603 - fixed arguments
    return tag


def served_port() -> int:
    """The port Moaref's API is served on for Core (chosen once per test session)."""
    global SERVED_PORT
    if SERVED_PORT is None:
        SERVED_PORT = _free_port()
    return SERVED_PORT


def core_reaches_moaref() -> str:
    """Moaref's API as Core's container calls it (its copy of the manifest's MOAREF_API_URL)."""
    return f"http://host.docker.internal:{served_port()}"


@dataclass
class Person:
    key: str
    name: str
    email: str
    browser: httpx.Client
    sub: str = ""
    tokens: dict[tuple[str, str], tuple[str, float]] = field(default_factory=dict)


class Core:
    """A running Core: its URLs, its mailbox and the people signed up in it."""

    def __init__(self, url: str, mailpit: str, kafka: str, receiver: str) -> None:
        self.url = url
        self.platform_url = f"{url}/platform/v1"
        self.mailpit = mailpit
        self.kafka = kafka  # the event bus Core publishes to, as the tests reach it
        self.hook_url = HOOK_URL
        self.receiver = receiver  # the same receiver as this process reaches it
        self.sms_domain = SMS_DOMAIN
        self.people: dict[str, Person] = {}
        self.orgs: dict[str, str] = {}
        self._agent_client: str | None = None

    # -- mail --------------------------------------------------------------------------------
    def mail_to(self, address: str, *, after: float, pattern: str) -> str:
        """The first match of ``pattern`` in the newest message to ``address`` since ``after``."""
        text = self.wait_mail(
            address, after=after, accept=lambda body: bool(re.search(pattern, body))
        )
        match = re.search(pattern, text)
        assert match
        return match.group(1)

    def mails(self, address: str, *, after: float = 0) -> list[str]:
        """The text of every message to ``address`` since ``after``, newest first, digits Latin."""
        texts = []
        with httpx.Client(base_url=self.mailpit, timeout=10) as mail:
            found = mail.get(
                "/api/v1/search", params={"query": f'to:"{address}"', "limit": 200}
            ).json()
            for message in found.get("messages", []):
                created = message.get("Created", "")
                if created and _epoch(created) + 1 < after:
                    continue
                text = mail.get(f"/api/v1/message/{message['ID']}").json()
                texts.append(_latin(f"{text.get('Text', '')}\n{text.get('HTML', '')}"))
        return texts

    def everything(self, *, after: float) -> list[tuple[list[str], str]]:
        """Every message Core sent since ``after`` (mail, and SMS through the mail gateway):
        its recipients and its text, digits Latin."""
        out = []
        with httpx.Client(base_url=self.mailpit, timeout=10) as mail:
            listed = mail.get("/api/v1/messages", params={"limit": 500}).json()
            for message in listed.get("messages", []):
                created = message.get("Created", "")
                if created and _epoch(created) + 1 < after:
                    continue
                text = mail.get(f"/api/v1/message/{message['ID']}").json()
                recipients = [str(to.get("Address", "")) for to in message.get("To") or []]
                out.append((recipients, _latin(f"{text.get('Text', '')}\n{text.get('HTML', '')}")))
        return out

    def wait_mail(
        self, address: str, *, after: float = 0, accept: Callable[[str], bool], timeout: float = 30
    ) -> str:
        """The newest message to ``address`` since ``after`` that ``accept`` takes; waits for it."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for text in self.mails(address, after=after):
                if accept(text):
                    return text
            time.sleep(0.3)
        raise AssertionError(f"no mail to {address} that the test accepts")

    # -- people ------------------------------------------------------------------------------
    def browser(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.url,
            follow_redirects=False,
            timeout=30,
            headers={"Accept-Language": "en"},
        )

    def sign_up(self, key: str, name: str, *, staff: bool = False) -> Person:
        email = (
            STAFF_EMAILS[key]
            if staff
            else f"{key.replace('_', '-')}.{secrets.token_hex(3)}@example.org"
        )
        browser = self.browser()
        csrf = _csrf(browser.get("/signup"))
        started = time.time()
        page = browser.post(
            "/signup",
            data={
                "name": name,
                "email": email,
                "password": PASSWORD,
                "csrf": csrf,
                "accept": "yes",
            },
        )
        assert page.status_code == 200, page.text[:500]
        code = self.mail_to(email, after=started, pattern=r"\b(\d{6})\b")
        done = browser.post(
            "/signin/code/verify",
            data={"email": email, "code": code, "csrf": csrf, "purpose": "verify"},
        )
        assert done.status_code in (302, 303), done.text[:500]
        person = Person(key=key, name=name, email=email, browser=browser)
        me = httpx.get(
            f"{self.platform_url}/me",
            headers={"Authorization": f"Bearer {self.token(person, 'openid profile')}"},
            timeout=10,
        )
        assert me.status_code == 200, me.text
        person.sub = str(me.json().get("id") or me.json().get("sub"))
        self.people[key] = person
        return person

    def sign_in_again(self, person: Person) -> None:
        """A fresh password sign-in in a new browser, as Core asks before a person changes how
        freely agents act for them (``step_up_required``); earlier tokens are dropped."""
        browser = self.browser()
        csrf = _csrf(browser.get("/signin"))
        page = browser.post(
            "/signin", data={"email": person.email, "password": PASSWORD, "csrf": csrf}
        )
        assert page.status_code in (302, 303), page.text[:500]
        person.browser.close()
        person.browser = browser
        person.tokens.clear()

    def create_org(self, key: str, owner: Person, name: str) -> str:
        created = httpx.post(
            f"{self.platform_url}/orgs",
            json={"name": name},
            headers={"Authorization": f"Bearer {self.token(owner, 'openid profile')}"},
            timeout=10,
        )
        assert created.status_code == 201, created.text
        org_id = str(created.json()["id"])
        self.orgs[key] = org_id
        return org_id

    def install(self, org_id: str, owner: Person, product: str = "moaref") -> list[str]:
        """The owner installs a product for the organisation (idempotent); the installed ids."""
        auth = {"Authorization": f"Bearer {self.token(owner, 'openid profile')}"}
        installed = httpx.put(
            f"{self.platform_url}/orgs/{org_id}/products/{product}", headers=auth, timeout=10
        )
        assert installed.status_code in (200, 201), installed.text
        listed = httpx.get(f"{self.platform_url}/orgs/{org_id}/products", headers=auth, timeout=10)
        assert listed.status_code == 200, listed.text
        return [item["product"] for item in listed.json()["items"]]

    def uninstall(self, org_id: str, owner: Person, product: str = "moaref") -> None:
        removed = httpx.delete(
            f"{self.platform_url}/orgs/{org_id}/products/{product}",
            headers={"Authorization": f"Bearer {self.token(owner, 'openid profile')}"},
            timeout=10,
        )
        assert removed.status_code == 204, removed.text

    def add_member(self, org_id: str, owner: Person, person: Person, role: str) -> None:
        started = time.time()
        invited = httpx.post(
            f"{self.platform_url}/orgs/{org_id}/invitations",
            json={"email": person.email, "role": role, "name": person.name},
            headers={
                "Authorization": f"Bearer {self.token(owner, 'openid profile')}",
                "X-Resana-Org": org_id,
            },
            timeout=10,
        )
        assert invited.status_code == 201, invited.text
        token = self.mail_to(person.email, after=started, pattern=r"/invitations/([A-Za-z0-9_\-]+)")
        csrf = _csrf(person.browser.get(f"/invitations/{token}"))
        accepted = person.browser.post(f"/invitations/{token}/accept", data={"csrf": csrf})
        assert accepted.status_code in (302, 303), accepted.text[:500]

    def set_product_roles(
        self, org_id: str, owner: Person, person: Person, roles: tuple[str, ...]
    ) -> None:
        """The owner gives a member Moaref's own roles (the manifest's ``roles``)."""
        changed = httpx.put(
            f"{self.platform_url}/orgs/{org_id}/members/{person.sub}/product-roles",
            json={"product": "moaref", "roles": list(roles)},
            headers={
                "Authorization": f"Bearer {self.token(owner, 'openid profile')}",
                "X-Resana-Org": org_id,
            },
            timeout=10,
        )
        assert changed.status_code == 200, changed.text
        assert sorted(changed.json()["roles"]) == sorted(roles), changed.text

    def received(self, path: str) -> list[dict[str, Any]]:
        """What the receiver got at ``path`` (receiver.py), oldest first."""
        answer = httpx.get(f"{self.receiver}/_received{path}", timeout=10)
        assert answer.status_code == 200, answer.text
        return list(answer.json()["items"])

    @staticmethod
    def e164_digits(phone: str) -> str:
        return _e164_digits(phone)

    def texts(self, phone: str, *, after: float = 0) -> list[str]:
        """The SMS Core sent to ``phone`` since ``after``, newest first."""
        return self.mails(f"{_e164_digits(phone)}@{self.sms_domain}", after=after)

    def wait_text(self, phone: str, *, after: float = 0, pattern: str) -> str:
        """The first match of ``pattern`` in the newest SMS to ``phone`` since ``after``."""
        return self.mail_to(
            f"{_e164_digits(phone)}@{self.sms_domain}", after=after, pattern=pattern
        )

    def grant(self, grant_id: str) -> dict[str, Any]:
        """Core's view of a consent grant, as the product holding it reads it."""
        answer = httpx.get(
            f"{self.platform_url}/grants/check",
            params={"grant_id": grant_id},
            headers={"Authorization": f"Bearer {self.service_token('moaref-api', 'platform')}"},
            timeout=10,
        )
        assert answer.status_code == 200, answer.text
        return dict(answer.json())

    def entitlements(self, org_id: str) -> dict[str, Any]:
        """Moaref's entitlements and recorded usage for an organisation, as Core keeps them."""
        answer = httpx.get(
            f"{self.platform_url}/entitlements",
            params={"org_id": org_id},
            headers={"Authorization": f"Bearer {self.service_token('moaref-api', 'platform')}"},
            timeout=10,
        )
        assert answer.status_code == 200, answer.text
        return dict(answer.json())

    def notifications(self, person: Person, org_id: str) -> list[dict[str, Any]]:
        """The person's in-app notifications in one organisation, as the Resana bell shows them."""
        answer = httpx.get(
            f"{self.platform_url}/notifications",
            params={"limit": 100},
            headers={
                "Authorization": f"Bearer {self.token(person, 'openid profile')}",
                "X-Resana-Org": org_id,
            },
            timeout=10,
        )
        assert answer.status_code == 200, answer.text
        return list(answer.json()["items"])

    def verify_phone(self, person: Person, phone: str) -> None:
        """Add ``phone`` to the person's Resana account with the code Core texts to it."""
        started = time.time()
        auth = {"Authorization": f"Bearer {self.token(person, 'openid profile')}"}
        sent = httpx.post(
            f"{self.platform_url}/me/phone",
            json={"phone": phone},
            headers={**auth, "Idempotency-Key": secrets.token_hex(8)},
            timeout=10,
        )
        assert sent.status_code == 202, sent.text
        box = f"{_e164_digits(phone)}@{self.sms_domain}"
        code = self.mail_to(box, after=started, pattern=r"\b(\d{6})\b")
        verified = httpx.post(
            f"{self.platform_url}/me/phone/verify",
            json={"code": code},
            headers={**auth, "Idempotency-Key": secrets.token_hex(8)},
            timeout=10,
        )
        assert verified.status_code == 200, verified.text

    def sms_reply(self, phone: str, text: str) -> None:
        """The applicant answers by SMS: the carrier posts the incoming SMS to Core's callback
        (Kavenegar's format), as it does in production."""
        answer = httpx.post(
            f"{self.url}/webhooks/sms/kavenegar",
            params={"secret": SMS_WEBHOOK_SECRET},
            data={"from": phone, "message": text},
            timeout=10,
        )
        assert answer.status_code == 200, answer.text
        assert answer.json().get("message_id"), answer.text

    def request_dsr(self, person: Person, kind: str, phone: str | None = None) -> str:
        """The person asks Resana for their data (``access``) or its deletion (``delete``)."""
        answer = httpx.post(
            f"{self.platform_url}/me/dsr",
            json={"kind": kind, **({"phone": phone} if phone else {})},
            headers={
                "Authorization": f"Bearer {self.token(person, 'openid profile')}",
                "Idempotency-Key": secrets.token_hex(8),
            },
            timeout=10,
        )
        assert answer.status_code == 202, answer.text
        return str(answer.json()["dsr_id"])

    def apply_on_board(self, person: Person, job_id: str, phone: str) -> None:
        """The person applies to a job on Resana's board with their account, in the browser."""
        page = person.browser.get(f"/jobs/{job_id}")
        assert page.status_code == 200, page.text[:500]
        applied = person.browser.post(
            f"/jobs/{job_id}/apply",
            data={"csrf": _csrf(page), "consent": "yes", "phone": phone, "cover_letter": ""},
        )
        assert applied.status_code in (302, 303), applied.text[:500]
        assert "applied=1" in applied.headers["location"], applied.headers["location"]

    def close_org(self, owner: Person, org_id: str) -> None:
        """The owner closes the organisation (Core answers 404 for it from then on)."""
        closed = httpx.post(
            f"{self.platform_url}/orgs/{org_id}/close",
            headers={
                "Authorization": f"Bearer {self.token(owner, 'openid profile')}",
                "Idempotency-Key": secrets.token_hex(8),
            },
            timeout=10,
        )
        assert closed.status_code == 200, closed.text
        assert closed.json()["status"] == "closed", closed.text

    def my_dsr(self, person: Person) -> list[dict[str, Any]]:
        answer = httpx.get(
            f"{self.platform_url}/me/dsr",
            headers={"Authorization": f"Bearer {self.token(person, 'openid profile')}"},
            timeout=10,
        )
        assert answer.status_code == 200, answer.text
        return list(answer.json()["items"])

    def set_plan(self, staff: Person, org_id: str, plan_id: str) -> None:
        """Move an organisation to ``plan_id`` the way Resana operations do, in Core's console."""
        csrf = _csrf(staff.browser.get("/admin/orgs"))
        changed = staff.browser.post(
            f"/admin/orgs/{org_id}/plan", data={"plan_id": plan_id, "csrf": csrf}
        )
        assert changed.status_code in (302, 303), changed.text[:500]

    def verify_company(self, owner: Person, staff: Person, org_id: str, legal_name: str) -> None:
        """The owner asks Resana to verify the company and Resana operations approve it, over
        the Platform API (Resana's job board lists verified companies only)."""
        asked = httpx.post(
            f"{self.platform_url}/orgs/{org_id}/verification",
            json={"legal_name": legal_name, "national_id": national_id()},
            headers={
                "Authorization": f"Bearer {self.token(owner, 'openid profile')}",
                "X-Resana-Org": org_id,
                "Idempotency-Key": secrets.token_hex(8),
            },
            timeout=10,
        )
        assert asked.status_code == 201, asked.text
        assert asked.json()["request"]["status"] == "pending", asked.text
        approved = httpx.post(
            f"{self.platform_url}/admin/orgs/{org_id}/verification",
            json={"approve": True, "note": "شناسه ملی و نام ثبتی بررسی شد"},
            headers={
                # core.admin is staff-only: Core grants it only to a request that names it
                "Authorization": f"Bearer {self.token(staff, 'openid profile core.admin')}",
                "Idempotency-Key": secrets.token_hex(8),
            },
            timeout=10,
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["company_verified"] is True, approved.text

    def token(
        self, person: Person, scope: str, *, agent: bool = False, resource: str | None = None
    ) -> str:
        """An access token for ``person`` from the authorization-code flow (PKCE), cached until
        two minutes before it expires; ``resource`` binds it to an MCP server (RFC 8707)."""
        cache_key = (scope, ("agent" if agent else "moaref") + (f"@{resource}" if resource else ""))
        cached = person.tokens.get(cache_key)
        if cached and cached[1] > time.time() + 120:
            return cached[0]
        client_id, redirect = (
            (self.agent_client(), AGENT_REDIRECT) if agent else ("moaref", WEB_REDIRECT)
        )
        verifier = secrets.token_urlsafe(48)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect,
            "scope": scope,
            "state": secrets.token_urlsafe(8),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            **({"resource": resource} if resource else {}),
        }
        answer = person.browser.get("/oauth/authorize", params=params)
        if answer.status_code == 200 and 'name="decision"' in answer.text:
            query = httpx.QueryParams(params)
            answer = person.browser.post(
                "/oauth/consent",
                data={"query": str(query), "decision": "allow", "csrf": _csrf(answer)},
            )
        assert answer.status_code in (302, 303), answer.text[:500]
        code = parse_qs(urlparse(answer.headers["location"]).query)["code"][0]
        issued = httpx.post(
            f"{self.url}/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect,
                "client_id": client_id,
                "code_verifier": verifier,
                **({"resource": resource} if resource else {}),
            },
            timeout=10,
        )
        assert issued.status_code == 200, issued.text
        body = issued.json()
        person.tokens[cache_key] = (body["access_token"], time.time() + int(body["expires_in"]))
        return str(body["access_token"])

    def agent_client(self) -> str:
        """An MCP client registered dynamically, as Claude or an IDE registers itself."""
        if self._agent_client is None:
            registered = httpx.post(
                f"{self.url}/oauth/register",
                json={
                    "client_name": "Hiring assistant (tests)",
                    "redirect_uris": [AGENT_REDIRECT],
                    "token_endpoint_auth_method": "none",
                    "grant_types": ["authorization_code", "refresh_token"],
                },
                timeout=10,
            )
            assert registered.status_code == 201, registered.text
            self._agent_client = str(registered.json()["client_id"])
        return self._agent_client

    def exchange(self, subject_token: str, *, audience: str, org_id: str | None = None) -> str:
        """RFC 8693 at Core's token endpoint, as Core's MCP gateway does for an agent's call:
        the agent client trades its token for a short-lived one for ``audience``."""
        issued = httpx.post(
            f"{self.url}/oauth/token",
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
                "client_id": self.agent_client(),
                "subject_token": subject_token,
                "subject_token_type": "urn:ietf:params:oauth:token-type:access_token",
                "audience": audience,
                **({"org_id": org_id} if org_id else {}),
            },
            timeout=10,
        )
        assert issued.status_code == 200, issued.text
        return str(issued.json()["access_token"])

    def service_token(self, client_id: str, scope: str) -> str:
        issued = httpx.post(
            f"{self.url}/oauth/token",
            data={"grant_type": "client_credentials", "scope": scope},
            auth=(client_id, f"{client_id}-dev-secret"),
            timeout=10,
        )
        assert issued.status_code == 200, issued.text
        return str(issued.json()["access_token"])


def _csrf(page: httpx.Response) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', page.text)
    assert match, f"no csrf field in {page.request.url}: {page.status_code} {page.text[:300]}"
    return match.group(1)


def national_id() -> str:
    """A company national ID (شناسه ملی) with a valid check digit, as Core checks it."""
    digits = [secrets.randbelow(10) for _ in range(10)]
    digits[0] = 1 + secrets.randbelow(9)
    tens = digits[9] + 2
    weights = (29, 27, 23, 19, 17, 29, 27, 23, 19, 17)
    remainder = sum((d + tens) * w for d, w in zip(digits, weights, strict=True)) % 11
    return "".join(map(str, digits)) + str(0 if remainder == 10 else remainder)


def _e164_digits(phone: str) -> str:
    digits = re.sub(r"\D", "", _latin(phone))
    return f"98{digits[1:]}" if digits.startswith("0") else digits


def _latin(text: str) -> str:
    return text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))


def _epoch(stamp: str) -> float:
    from datetime import datetime

    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


@contextmanager
def running_core(network: Network, database_url: str) -> Iterator[Core]:
    """Mailpit and Core on ``network``; ``database_url`` is Core's database as seen from there."""
    manifests = Path(tempfile.mkdtemp(prefix="moaref-manifests-"))
    shutil.copy(REPO / "deploy" / "resana" / "product.yaml", manifests / "moaref.yaml")
    for product in PEER_MANIFESTS:
        source = CORE_SOURCE / "deploy" / "products" / f"{product}.yaml"
        if source.exists():
            shutil.copy(source, manifests / f"{product}.yaml")
    manifests.chmod(0o755)
    for path in manifests.iterdir():
        path.chmod(0o644)
    port, kafka_port = _free_port(), _free_port()
    url = f"http://localhost:{port}"
    mailpit = (
        DockerContainer(MAILPIT_IMAGE)
        .with_network(network)
        .with_network_aliases("mailpit")
        .with_exposed_ports(8025)
    )
    redpanda = (
        DockerContainer(REDPANDA_IMAGE)
        .with_network(network)
        .with_network_aliases("redpanda")
        .with_bind_ports(kafka_port, kafka_port)
        .with_command(
            [
                "redpanda",
                "start",
                "--mode=dev-container",
                "--smp=1",
                "--overprovisioned",
                f"--kafka-addr=internal://0.0.0.0:9092,external://0.0.0.0:{kafka_port}",
                f"--advertise-kafka-addr=internal://redpanda:9092,external://localhost:{kafka_port}",
            ]
        )
    )
    receiver = (
        DockerContainer(PYTHON_IMAGE)
        .with_network(network)
        .with_network_aliases("hooks")
        .with_exposed_ports(RECEIVER_PORT)
        .with_volume_mapping(str(Path(__file__).with_name("receiver.py")), "/receiver.py", "ro")
        .with_command(["python", "/receiver.py", str(RECEIVER_PORT)])
    )
    with mailpit, redpanda, receiver:
        _wait_for_kafka(redpanda)
        receiver_url = (
            f"http://{receiver.get_container_host_ip()}:{receiver.get_exposed_port(RECEIVER_PORT)}"
        )
        _wait_for_http(f"{receiver_url}/healthz")
        mail_url = f"http://{mailpit.get_container_host_ip()}:{mailpit.get_exposed_port(8025)}"
        core = (
            DockerContainer(core_image())
            .with_network(network)
            .with_network_aliases("core")
            .with_bind_ports(8080, port)
            .with_volume_mapping(str(manifests), "/manifests", "ro")
            .with_env("CORE_ENV", "test")
            .with_env("CORE_SECRET_KEY", secrets.token_urlsafe(48))
            .with_env("CORE_CONTACT_HASH_KEY", secrets.token_urlsafe(48))
            .with_env("CORE_DATABASE_URL", database_url)
            .with_env("CORE_ISSUER", url)
            .with_env("CORE_PUBLIC_URL", url)
            .with_env("CORE_PRODUCT_MANIFESTS", "/manifests")
            .with_env("CORE_SMTP_HOST", "mailpit")
            .with_env("CORE_SMTP_PORT", "1025")
            .with_env("CORE_SMTP_STARTTLS", "false")
            .with_env("CORE_SMS_PROVIDER", "smtp")  # e-mail-to-SMS gateway: SMS land in Mailpit
            .with_env("CORE_SMS_SMTP_DOMAIN", SMS_DOMAIN)
            .with_env("CORE_SMS_WEBHOOK_SECRET", SMS_WEBHOOK_SECRET)
            .with_env("CORE_WORKERS_EMBEDDED", "true")
            .with_env("CORE_KAFKA_BOOTSTRAP", "redpanda:9092")
            .with_env("CORE_STAFF_EMAILS", json.dumps(list(STAFF_EMAILS.values())))
            .with_env("CORE_WEBHOOK_ALLOW_PRIVATE", "true")  # receivers live on the test network
            # an account deletion is erased by Core's scheduler job at once, not after 72 hours
            .with_env("CORE_DSR_ERASE_AFTER_HOURS", "0")
            .with_env("CORE_SCHEDULER_ERASURE_SECONDS", "1")
            .with_env("CORE_LOG_JSON", "false")
            .with_env("MOAREF_API_URL", core_reaches_moaref())
            .with_kwargs(
                entrypoint=["sh", "-c"], extra_hosts={"host.docker.internal": "host-gateway"}
            )
            .with_command(["resana-core migrate && exec resana-core serve --port 8080"])
        )
        if os.environ.get("OPENROUTER_API_KEY"):  # the llm tests: Core asks free models
            core = core.with_env("OPENROUTER_API_KEY", os.environ["OPENROUTER_API_KEY"])
        ca = os.environ.get("TEST_CA_FILE")  # a TLS-inspecting proxy between Core and the internet
        if ca:
            core = core.with_volume_mapping(ca, "/etc/ssl/test-ca.pem", "ro").with_env(
                "SSL_CERT_FILE", "/etc/ssl/test-ca.pem"
            )
        with core:
            deadline = time.monotonic() + 120
            while True:
                try:
                    ready = httpx.get(f"{url}/.well-known/openid-configuration", timeout=2)
                    if ready.status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                if time.monotonic() > deadline:
                    logs = core.get_logs()
                    raise RuntimeError(
                        "Core did not start:\n" + b"".join(logs).decode(errors="replace")[-4000:]
                    )
                time.sleep(1)
            running = Core(url, mail_url, f"localhost:{kafka_port}", receiver_url)
            try:
                yield running
            finally:
                for person in running.people.values():
                    person.browser.close()
    shutil.rmtree(manifests, ignore_errors=True)


def dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1)
