"""Fictional Persian demo data for screenshots, GIFs, e2e and local runs (``make seed-demo``).

The story of product doc §1: an online store of 280 people in Tehran runs its first referral
programme. Everything goes through the running compose stack, the way people would do it:

* Resana Core: the demo people sign up on Core's pages (the codes come from Mailpit), the owner
  creates the organisation, installs Moaref and invites the staff, Resana operations (an address in
  ``CORE_STAFF_EMAILS``) moves it to the Growth plan in Core's console, and the people being
  referred add their mobile number to their Resana account with the code Core texts them (in the
  compose stack each SMS is a mail to ``98…@sms.localhost`` in Mailpit);
* Moaref: everyone signs in with the ``moaref`` client's authorization-code flow (PKCE) and uses
  Moaref's API. HR builds the programme and its jobs and invites employees; the employees join
  with the link Core texted them and share their own links; friends open those links on
  moaref-share and apply; referrers refer people directly and the candidates confirm with the
  link Core texted them; the recruiter moves referrals; HR confirms employment, the approver
  approves and HR exports and pays the payroll batch.

The seed takes minutes, not months: every referral is dated today. Start dates are typed the way
HR records them after the fact (100, 95 and 20 days ago), so the rewards stand at every stage:
one paid, one waiting for the approver, one in probation.

Running it twice changes nothing: people sign in instead of signing up, and an organisation that
already has a programme is left alone. ``--env admin`` prints ``TOKEN=…`` and ``ORG=…`` for a
seeded person instead (``make token``), for curl and the contract fuzzer.
"""

import argparse
import base64
import hashlib
import re
import secrets
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

CSRF = re.compile(r'name="csrf" value="([^"]+)"')
CODE = re.compile(r"\b(\d{6})\b")
LATIN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
RESOURCES = (
    "programs", "jobs", "campaigns", "members", "referrals", "me", "rewards", "payroll", "ats",
    "settings",
)  # fmt: skip
SCOPES = " ".join(
    ["openid", "profile", "email"]
    + [f"moaref.{r}:{a}" for r in RESOURCES for a in ("read", "write")]
    + ["moaref.reports:read"]
)
ORG_NAME = "فروشگاه اینترنتی نمونه"
PLAN = "moaref-growth"  # campaigns, rewards, reports and fairness (deploy/resana/product.yaml)
PDF = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"

# key → (name, Core role in the organisation, Moaref roles, mobile); "admin" owns it
STAFF: dict[str, tuple[str, str, tuple[str, ...], str]] = {
    "admin": ("نگار احمدی", "owner", (), "09120000001"),
    "approver": ("مهسا رضایی", "employee", ("moaref_reward_approver",), "09120000002"),
    "recruiter": ("کاوه موسوی", "recruiter", (), "09120000003"),
    "manager": ("مریم کاظمی", "hiring_manager", (), "09120000004"),
    "reza": ("رضا احمدی", "employee", (), "09120000005"),
    "ali": ("علی رضایی", "employee", (), "09120000006"),
    "zahra": ("زهرا موسوی", "employee", (), "09120000007"),
    "hamid": ("حمید نوری", "employee", (), "09120000008"),
    "leila": ("لیلا صادقی", "employee", (), "09120000009"),
}
# employees in Moaref's programme: key → (department, employee code)
EMPLOYEES = {
    "reza": ("فروش", "1042"),
    "ali": ("فنی", "1107"),
    "zahra": ("عملیات", "1213"),
    "hamid": ("فنی", "1150"),
    "leila": ("پشتیبانی", "1288"),
    "admin": ("منابع انسانی", "1001"),
}
# people being referred: a Resana account with a verified mobile and no organisation. nima is
# referred but never confirms (no account); tara is left for the e2e apply flow.
CANDIDATES = {
    "sina": ("سینا محمدی", "09123456789"),
    "neda": ("ندا حسینی", "09351112233"),
    "parisa": ("پریسا کرمی", "09121110001"),
    "omid": ("امید جعفری", "09121110002"),
    "sara": ("سارا رحیمی", "09121110003"),
    "arash": ("آرش قاسمی", "09121110004"),
    "mina": ("مینا اکبری", "09121110005"),
    "kian": ("کیان فرهادی", "09121110006"),
    "tara": ("تارا شریفی", "09121110008"),
}
NIMA = ("نیما رستمی", "09121110007")
PEOPLE = sorted({*STAFF, *CANDIDATES})

TERMS = """# قوانین برنامه‌ی معرفی فروشگاه اینترنتی نمونه

- پاداش هر استخدام موفق ۱۵ میلیون تومان است (آگهی‌های فنی ۲۰ میلیون).
- پاداش پس از پایان دوره‌ی آزمایشی سه‌ماهه و تأیید اشتغال پرداخت می‌شود.
- اعتبار با اولین معرفی است که خود کاندید تأیید کرده باشد.
- معرف در مصاحبه و تصمیم درباره‌ی فرد معرفی‌شده شرکت نمی‌کند.
- پاداش در فیش حقوقی ماه بعد از تأیید پرداخت می‌شود."""
JOBS = [
    ("android", "برنامه‌نویس اندروید", "فنی", "تهران",
     "کاتلین، Jetpack Compose و تجربه‌ی اپ‌های پرمخاطب."),
    ("designer", "طراح محصول", "فنی", "تهران",
     "طراحی تجربه‌ی خرید در اپ و وب، از پژوهش تا نمونه‌ی اولیه."),
    ("sales", "کارشناس فروش سازمانی", "فروش", "تهران",
     "فروش به کسب‌وکارها و مدیریت حساب‌های کلیدی."),
    ("warehouse", "انباردار", "عملیات", "کرج",
     "مدیریت ورود و خروج کالا در انبار مرکزی؛ شیفت صبح."),
    ("support", "کارشناس پشتیبانی مشتریان", "پشتیبانی", "مشهد",
     "پاسخ‌گویی تلفنی و چت به مشتریان."),
    ("data", "تحلیل‌گر داده", "فنی", "تهران", "SQL، داشبورد و تحلیل قیف فروش."),
]  # fmt: skip
LINKS = [
    ("reza", "sales"),
    ("reza", "android"),
    ("ali", "android"),
    ("ali", "data"),
    ("zahra", "warehouse"),
    ("hamid", "designer"),
    ("leila", "support"),
]
CHANNELS = ["bale", "bale", "bale", "telegram", "telegram", "whatsapp", "copy", "qr"]
ENDORSEMENTS = {
    "former_colleague": "دو سال در یک تیم کار کرده‌ایم؛ دقیق و قابل اعتماد است.",
    "family": "پسرخاله‌ام است؛ سه سال پشتیبانی تلفنی یک فروشگاه آنلاین را انجام داده.",
    "classmate": "هم‌کلاسی دانشگاه بودیم؛ نمونه‌کارهای طراحی‌اش را از نزدیک دیده‌ام.",
}
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/140.0 Mobile Safari/537.36"
)


@dataclass
class Config:
    core: str
    api: str
    share: str
    mailpit: str
    web: str
    password: str
    domain: str
    ops_email: str


@dataclass
class Person:
    key: str
    email: str
    browser: httpx.Client
    tokens: dict[str, str] = field(default_factory=dict)
    sub: str = ""


def say(message: str) -> None:
    print(message, flush=True)


def csrf_of(page: httpx.Response) -> str:
    found = CSRF.search(page.text)
    if not found:
        raise SystemExit(f"no form on {page.url} ({page.status_code})")
    return found.group(1)


def ok(response: httpx.Response, *statuses: int) -> Any:
    if response.status_code not in (statuses or (200,)):
        request = response.request
        raise SystemExit(
            f"{request.method} {request.url.path}: {response.status_code} {response.text}"
        )
    return response.json() if response.content else None


def key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def until[T](what: str, attempt: Callable[[], T | None], timeout: float = 90) -> T:
    """``attempt()`` until it answers something; the worker and Core work in the background."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = attempt()
        if found is not None:
            return found
        time.sleep(1)
    raise SystemExit(f"timed out waiting for {what}")


# -- Mailpit: every mail and SMS of the stack ---------------------------------------------------
def sms_box(mobile: str) -> str:
    return f"98{mobile[1:]}@sms.localhost"  # Core's e-mail-to-SMS gateway (CORE_SMS_SMTP_DOMAIN)


def seen(cfg: Config, address: str) -> set[str]:
    with httpx.Client(base_url=cfg.mailpit, timeout=10) as mail:
        found = mail.get("/api/v1/search", params={"query": f'to:"{address}"', "limit": 200})
    return {m["ID"] for m in found.json().get("messages", [])}


def new_match(cfg: Config, address: str, before: set[str], pattern: re.Pattern[str]) -> str:
    """The first match of ``pattern`` in a message to ``address`` that was not there before."""
    with httpx.Client(base_url=cfg.mailpit, timeout=10) as mail:

        def attempt() -> str | None:
            found = mail.get("/api/v1/search", params={"query": f'to:"{address}"', "limit": 50})
            for item in found.json().get("messages", []):
                if item["ID"] in before:
                    continue
                text = mail.get(f"/api/v1/message/{item['ID']}").json()
                body = f"{text.get('Text', '')}\n{text.get('HTML', '')}".translate(LATIN)
                match = pattern.search(body)
                if match:
                    return match.group(1)
            return None

        return until(f"a message to {address}", attempt)


# -- Resana Core ---------------------------------------------------------------------------------
def person(cfg: Config, key_: str, name: str, email: str | None = None) -> Person:
    """A browser signed in to Core, signing the person up the first time."""
    email = email or f"{key_}@{cfg.domain}"
    browser = httpx.Client(
        base_url=cfg.core, timeout=30, follow_redirects=False, headers={"Accept-Language": "fa"}
    )
    while True:
        csrf = csrf_of(browser.get("/signin"))
        before = seen(cfg, email)
        signed_in = browser.post(
            "/signin", data={"email": email, "password": cfg.password, "csrf": csrf, "next": ""}
        )
        if signed_in.status_code != 429:  # Core limits password sign-ins per address and minute
            break
        time.sleep(int(signed_in.headers.get("Retry-After", "20")))
    if signed_in.status_code in (302, 303):
        return Person(key_, email, browser)
    if not (signed_in.status_code == 200 and 'name="code"' in signed_in.text):
        # no account yet (an account whose address was never confirmed gets a new code instead)
        csrf = csrf_of(browser.get("/signup"))
        signed_up = browser.post(
            "/signup",
            data={
                "name": name,
                "email": email,
                "password": cfg.password,
                "csrf": csrf,
                "accept": "yes",
            },
        )
        if signed_up.status_code != 200:
            raise SystemExit(f"could not sign up {email}: {signed_up.status_code}")
    code = new_match(cfg, email, before, CODE)
    verified = browser.post(
        "/signin/code/verify",
        data={"email": email, "code": code, "csrf": csrf, "purpose": "verify"},
    )
    if verified.status_code not in (302, 303):
        raise SystemExit(f"could not verify {email}: {verified.status_code}")
    return Person(key_, email, browser)


def token(cfg: Config, who: Person, scope: str = SCOPES) -> str:
    """The authorization-code flow of the web app's ``moaref`` client (public, PKCE S256)."""
    if scope in who.tokens:
        return who.tokens[scope]
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    redirect = f"{cfg.web}/api/auth/callback"
    params = {
        "response_type": "code",
        "client_id": "moaref",
        "redirect_uri": redirect,
        "scope": scope,
        "state": secrets.token_urlsafe(8),
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    answer = who.browser.get("/oauth/authorize", params=params)
    if answer.status_code == 200 and 'name="decision"' in answer.text:
        answer = who.browser.post(
            "/oauth/consent",
            data={
                "query": str(httpx.QueryParams(params)),
                "decision": "allow",
                "csrf": csrf_of(answer),
            },
        )
    if answer.status_code not in (302, 303):
        raise SystemExit(f"sign-in of {who.email} was refused: {answer.status_code}")
    code = parse_qs(urlsplit(answer.headers["location"]).query)["code"][0]
    issued = httpx.post(
        f"{cfg.core}/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect,
            "client_id": "moaref",
            "code_verifier": verifier,
        },
        timeout=10,
    )
    issued.raise_for_status()
    who.tokens[scope] = str(issued.json()["access_token"])
    return who.tokens[scope]


def core(
    cfg: Config, who: Person, org_id: str | None = None, scope: str = "openid profile"
) -> httpx.Client:
    """Core's Platform API with the person's own token (its default core.* scopes)."""
    headers = {"Authorization": f"Bearer {token(cfg, who, scope)}"}
    if org_id:
        headers["X-Resana-Org"] = org_id
    return httpx.Client(base_url=f"{cfg.core}/platform/v1", timeout=30, headers=headers)


def sub_of(cfg: Config, who: Person) -> str:
    if not who.sub:
        with core(cfg, who) as api:
            me = ok(api.get("/me"))
        who.sub = str(me.get("id") or me.get("sub"))
    return who.sub


def organisation(cfg: Config, owner: Person) -> str:
    with core(cfg, owner) as api:
        for org in ok(api.get("/me")).get("orgs") or []:
            if org.get("name") == ORG_NAME:
                return str(org["id"])
        return str(ok(api.post("/orgs", json={"name": ORG_NAME}, headers=key()), 201)["id"])


def seeded_org(cfg: Config, admin: Person) -> str | None:
    """The demo organisation, when an earlier run already gave it a programme."""
    with core(cfg, admin) as api:
        orgs = ok(api.get("/me")).get("orgs") or []
    org_id = next((str(o["id"]) for o in orgs if o.get("name") == ORG_NAME), None)
    if org_id is None:
        return None
    answer = httpx.get(
        f"{cfg.api}/v1/programs",
        headers={"Authorization": f"Bearer {token(cfg, admin)}", "X-Resana-Org": org_id},
        timeout=60,
    )
    return org_id if answer.status_code == 200 and answer.json().get("items") else None


def install_moaref(cfg: Config, owner: Person, org_id: str) -> None:
    """Moaref acts for an organisation only once Resana installed it there (idempotent)."""
    with core(cfg, owner, org_id) as api:
        ok(api.put(f"/orgs/{org_id}/products/moaref"), 200, 201)


def join_org(cfg: Config, owner: Person, org_id: str, member: Person, name: str, role: str) -> None:
    with core(cfg, member) as api:
        if any(o.get("id") == org_id for o in ok(api.get("/me")).get("orgs") or []):
            return
    before = seen(cfg, member.email)
    with core(cfg, owner, org_id) as api:
        ok(
            api.post(
                f"/orgs/{org_id}/invitations",
                json={"email": member.email, "role": role, "name": name},
                headers=key(),
            ),
            201,
        )
    invitation = new_match(cfg, member.email, before, re.compile(r"/invitations/([A-Za-z0-9_\-]+)"))
    page = member.browser.get(f"/invitations/{invitation}")
    accepted = member.browser.post(
        f"/invitations/{invitation}/accept", data={"csrf": csrf_of(page)}
    )
    if accepted.status_code not in (302, 303):
        raise SystemExit(f"{member.email} could not accept the invitation: {accepted.status_code}")
    member.tokens.clear()  # the next token names the organisation


def product_roles(
    cfg: Config, owner: Person, org_id: str, member: Person, roles: tuple[str, ...]
) -> None:
    with core(cfg, owner, org_id) as api:
        ok(
            api.put(
                f"/orgs/{org_id}/members/{sub_of(cfg, member)}/product-roles",
                json={"product": "moaref", "roles": list(roles)},
            )
        )


def verify_mobile(cfg: Config, who: Person, mobile: str) -> None:
    """The person adds ``mobile`` to their Resana account with the code Core texts to it."""
    with core(cfg, who) as api:
        if ok(api.get("/me")).get("phone_number_verified"):
            return
        before = seen(cfg, sms_box(mobile))
        ok(api.post("/me/phone", json={"phone": mobile}, headers=key()), 202)
        code = new_match(cfg, sms_box(mobile), before, CODE)
        ok(api.post("/me/phone/verify", json={"code": code}, headers=key()))


def set_plan(ops: Person, org_id: str) -> None:
    """Resana operations move the organisation to the plan, in Core's console."""
    page = ops.browser.get("/admin/orgs")
    moved = ops.browser.post(
        f"/admin/orgs/{org_id}/plan", data={"plan_id": PLAN, "csrf": csrf_of(page)}
    )
    if moved.status_code not in (302, 303):
        raise SystemExit(f"could not move the organisation to {PLAN}: {moved.status_code}")


# -- Moaref --------------------------------------------------------------------------------------
class Moaref:
    """Moaref's API as each person (their own token), and the share-link service."""

    def __init__(self, cfg: Config, people: dict[str, Person], org_id: str) -> None:
        self.cfg, self.people, self.org_id = cfg, people, org_id
        self.http = httpx.Client(base_url=cfg.api, timeout=60, headers={"Accept-Language": "fa"})

    def call(self, who: str, method: str, path: str, *, org: bool = True, **kwargs: Any) -> Any:
        headers = {"Authorization": f"Bearer {token(self.cfg, self.people[who])}"}
        if org:
            headers["X-Resana-Org"] = self.org_id
        headers.update(kwargs.pop("headers", {}))
        response = self.http.request(method, path, headers=headers, **kwargs)
        return ok(response, 200, 201, 202)

    def versioned(
        self, who: str, path: str, change: dict[str, Any], post: str | None = None
    ) -> Any:
        headers = {
            "Authorization": f"Bearer {token(self.cfg, self.people[who])}",
            "X-Resana-Org": self.org_id,
        }
        etag = ok_etag(self.http.get(path, headers=headers))
        if post:
            return self.call(who, "POST", post, json=change, headers={"If-Match": etag})
        return self.call(who, "PATCH", path, json=change, headers={"If-Match": etag})


def ok_etag(response: httpx.Response) -> str:
    ok(response)
    return response.headers["etag"]


def build_programme(m: Moaref) -> tuple[dict[str, Any], dict[str, str]]:
    m.versioned(
        "admin",
        "/v1/settings",
        {
            "branding": {
                "name": ORG_NAME,
                "accent": "#8B5CF6",
                "welcome": "در فروشگاه نمونه، هر روز برای میلیون‌ها خرید ساده‌تر کار می‌کنیم.",
            },
            "hr_digest": "daily",
        },
    )
    program = m.call(
        "admin",
        "POST",
        "/v1/programs",
        json={
            "name": "برنامه‌ی معرفی ۱۴۰۵",
            "default_reward": {"amount": 150_000_000},
            "default_probation_days": 90,
            "leaderboard_enabled": True,
            "direct_referral_enabled": True,
            "panel_exclusion_attested": True,
        },
    )
    m.call(
        "admin",
        "POST",
        f"/v1/programs/{program['id']}/terms",
        json={"body_md": TERMS, "change_summary": "نسخه‌ی اول"},
    )
    m.call(
        "admin",
        "POST",
        f"/v1/programs/{program['id']}/reward-rules",
        json={"scope": "department", "department": "فنی", "amount": {"amount": 200_000_000}},
    )
    program = m.call("admin", "POST", f"/v1/programs/{program['id']}/activate")
    jobs: dict[str, str] = {}
    for job_key, title, department, city, summary in JOBS:
        job = m.call(
            "admin",
            "POST",
            "/v1/jobs",
            json={
                "program_id": program["id"],
                "title": title,
                "department": department,
                "city": city,
                "summary": summary,
                "status": "open",
                "resume_required": job_key == "data",
            },
        )
        jobs[job_key] = job["id"]
    m.call(
        "admin",
        "POST",
        "/v1/payroll-mappings",
        json={
            "name": "سپیدار",
            "format": "xlsx",
            "encoding": "utf8_bom",
            "amount_unit": "IRR",
            "date_format": "jalali",
            "payroll_item_code": "4120",
            "columns": [
                {"source": "employee_code", "header": "کد پرسنلی"},
                {"source": "referrer_name", "header": "نام و نام خانوادگی"},
                {"source": "payroll_item_code", "header": "کد قلم"},
                {"source": "amount", "header": "مبلغ"},
                {"source": "period", "header": "دوره"},
            ],
        },
    )
    return program, jobs


def enrol_employees(m: Moaref) -> None:
    """HR invites each employee by mobile; Core texts the invitation; the employee signs in,
    redeems it from the text, accepts the programme's terms and sets their preferences."""
    for who, (department, code) in EMPLOYEES.items():
        name, _, _, mobile = STAFF[who]
        before = seen(m.cfg, sms_box(mobile))
        m.call(
            "admin",
            "POST",
            "/v1/members",
            json={"name": name, "mobile": mobile, "department": department, "employee_code": code},
        )
        invitation = new_match(
            m.cfg, sms_box(mobile), before, re.compile(r"/join/([A-Za-z0-9_\-]+)")
        )
        m.call(who, "POST", "/v1/members/join", json={"token": invitation})
        for program in m.call(who, "GET", "/v1/me")["programs"]:
            m.call(
                who,
                "POST",
                "/v1/me/terms/accept",
                json={"program_id": program["id"], "version": program["terms_version"]},
            )
        if who != "admin":
            m.call(
                who,
                "PUT",
                "/v1/me/preferences",
                json={"leaderboard_opt_in": who != "leila", "show_name_on_links": True},
            )


def share_links(m: Moaref, jobs: dict[str, str]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (who, job): m.call(who, "POST", "/v1/me/share-links", json={"job_id": jobs[job]})
        for who, job in LINKS
    }


def visits(m: Moaref, links: dict[tuple[str, str], dict[str, Any]]) -> int:
    """Friends open the links on moaref-share (from their own phones and addresses); it counts a
    visit once per visitor and day and hands the clicks to the API in batches."""
    counted = 0
    with httpx.Client(base_url=m.cfg.share, timeout=10, follow_redirects=False) as share:
        for n, ((_, job), link) in enumerate(links.items()):
            for visitor in range({"android": 40, "sales": 18, "data": 25}.get(job, 10)):
                answer = share.get(
                    f"/r/{link['code']}",
                    params={"s": CHANNELS[visitor % len(CHANNELS)]},
                    headers={
                        "User-Agent": MOBILE_UA,
                        "X-Forwarded-For": f"10.{20 + n}.{visitor // 250}.{visitor % 250 + 1}",
                    },
                )
                if answer.status_code != 302:
                    raise SystemExit(
                        f"moaref-share answered {answer.status_code} for /r/{link['code']}"
                    )
                counted += 1
    return counted


def extras(m: Moaref, program: dict[str, Any], jobs: dict[str, str]) -> None:
    now = datetime.now(UTC)
    campaign = m.call(
        "admin",
        "POST",
        "/v1/campaigns",
        json={
            "program_id": program["id"],
            "name": "کمپین پاییز فنی",
            "job_ids": [jobs["android"], jobs["data"]],
            "multiplier": "2",
            "starts_at": (now - timedelta(days=3)).isoformat(),
            "ends_at": (now + timedelta(days=11)).isoformat(),
            "announcement": (
                "تا پایان آبان، پاداش معرفی برنامه‌نویس اندروید و تحلیل‌گر داده دوبرابر است!"
            ),
            "channels": ["bale", "telegram", "in_app"],
        },
    )
    m.call("admin", "POST", f"/v1/campaigns/{campaign['id']}/announce", json={"confirm": True})
    m.call(
        "admin",
        "POST",
        "/v1/ats-connections",
        json={"name": "ایمیل تیم جذب", "kind": "email", "email_to": "talent@example.ir"},
    )
    for period, total in (("1405-05", 9), ("1405-06", 12), ("1405-07", 11)):
        m.call("admin", "PUT", f"/v1/hiring-stats/{period}", json={"total_hires": total})


def from_phone(candidate: str) -> dict[str, str]:
    """Each candidate applies from their own phone (the public routes limit submissions per IP)."""
    return {"X-Forwarded-For": f"10.14.5.{list(CANDIDATES).index(candidate) + 1}"}


def apply(m: Moaref, code: str, candidate: str, *, see: bool, channel: str) -> str:
    name = CANDIDATES[candidate][0]
    applied = m.call(
        candidate,
        "POST",
        f"/v1/public/apply/{code}",
        org=False,
        headers=from_phone(candidate),
        json={
            "name": name,
            "email": f"{candidate}@example.ir",
            "consent": True,
            "referrer_can_see_status": see,
            "channel": channel,
        },
    )
    return str(applied["referral_id"])


def refer(
    m: Moaref, referrer: str, job_id: str, candidate: tuple[str, str], relationship: str
) -> str:
    referral = m.call(
        referrer,
        "POST",
        "/v1/me/referrals",
        json={
            "job_id": job_id,
            "candidate": {"name": candidate[0], "mobile": candidate[1]},
            "relationship": relationship,
            "endorsement": ENDORSEMENTS[relationship],
        },
    )
    return str(referral["id"])


def confirm(m: Moaref, candidate: str, before: set[str]) -> None:
    """The candidate opens the link Core texted them, signs in and confirms with consent."""
    name, mobile = CANDIDATES[candidate]
    invitation = new_match(m.cfg, sms_box(mobile), before, re.compile(r"/i/([A-Za-z0-9_\-]+)"))
    job = m.call(candidate, "GET", f"/v1/public/invitations/{invitation}", org=False)
    body: dict[str, Any] = {"name": name, "consent": True}
    if job["resume_required"]:
        upload = m.call(
            candidate,
            "POST",
            f"/v1/public/invitations/{invitation}/resume",
            org=False,
            json={"filename": "resume.pdf", "content_type": "application/pdf", "size": len(PDF)},
        )
        stored = httpx.put(
            upload["upload_url"],
            content=PDF,
            headers={"Content-Type": "application/pdf"},
            timeout=30,
        )
        if stored.status_code not in (200, 201, 204):
            raise SystemExit(
                f"Core's storage refused the résumé: {stored.status_code} {stored.text}"
            )
        body["resume_file_id"] = upload["file_id"]
    m.call(
        candidate,
        "POST",
        f"/v1/public/invitations/{invitation}/confirm",
        org=False,
        json=body,
        headers=from_phone(candidate),
    )


def move(m: Moaref, referral_id: str, *steps: str, **final: Any) -> None:
    for i, status in enumerate(steps):
        body: dict[str, Any] = {"status": status}
        if i == len(steps) - 1:
            body.update(final)
        m.call("recruiter", "POST", f"/v1/referrals/{referral_id}/status", json=body)


def referrals(
    m: Moaref, jobs: dict[str, str], links: dict[tuple[str, str], dict[str, Any]]
) -> dict[str, str]:
    today = datetime.now(UTC).date()
    r: dict[str, str] = {}
    for candidate, (referrer, job), see, channel in [
        ("sina", ("reza", "android"), True, "bale"),
        ("parisa", ("ali", "android"), True, "telegram"),
        ("omid", ("zahra", "warehouse"), True, "bale"),
        ("sara", ("hamid", "designer"), False, "whatsapp"),
        ("arash", ("leila", "support"), True, "bale"),
        ("mina", ("reza", "sales"), True, "copy"),
    ]:
        r[candidate] = apply(m, links[(referrer, job)]["code"], candidate, see=see, channel=channel)
    for candidate, referrer, job, relationship in [
        ("neda", "ali", "data", "former_colleague"),
        ("kian", "leila", "support", "family"),
    ]:
        before = seen(m.cfg, sms_box(CANDIDATES[candidate][1]))
        r[candidate] = refer(
            m,
            referrer,
            jobs[job],
            (CANDIDATES[candidate][0], CANDIDATES[candidate][1]),
            relationship,
        )
        confirm(m, candidate, before)
    refer(m, "hamid", jobs["designer"], NIMA, "classmate")  # waits for nima, who never answers
    # referrals that came through a link: the referrer says how they know the person
    for candidate, referrer, relationship in [
        ("sina", "reza", "former_colleague"),
        ("parisa", "ali", "friend"),
        ("omid", "zahra", "acquaintance"),
        ("sara", "hamid", "classmate"),
        ("arash", "leila", "friend"),
    ]:
        m.call(
            referrer,
            "POST",
            f"/v1/me/referrals/{r[candidate]}/relationship",
            json={"relationship": relationship},
        )

    def days_ago(n: int) -> str:
        return (today - timedelta(days=n)).isoformat()

    move(m, r["sina"], "in_review", "interviewing", "offer", "hired", hire_date=days_ago(100))
    move(m, r["parisa"], "in_review", "interviewing", "hired", hire_date=days_ago(95))
    move(m, r["omid"], "in_review", "interviewing", "hired", hire_date=days_ago(20))
    move(m, r["sara"], "in_review", "interviewing")
    move(m, r["neda"], "in_review")
    move(m, r["arash"], "in_review", "not_selected", reason="سابقه‌ی پشتیبانی تلفنی کافی نبود")
    m.call(
        "recruiter",
        "POST",
        f"/v1/referrals/{r['sara']}/notes",
        json={"body": "مصاحبه‌ی اول عالی بود؛ نمونه‌کارهای اپ موبایل قوی دارد."},
    )
    return r


def rewards(m: Moaref, r: dict[str, str]) -> None:
    """One reward paid in this month's payroll, one waiting for the approver, one in probation."""

    def opened() -> dict[str, dict[str, Any]] | None:
        items = m.call("admin", "GET", "/v1/rewards", params={"limit": 50})["items"]
        by_referral = {w["referral_id"]: w for w in items}
        return by_referral if all(r[n] in by_referral for n in ("sina", "parisa", "omid")) else None

    by_referral = until("the hires' rewards", opened)
    for name in ("sina", "parisa"):
        reward = by_referral[r[name]]
        m.versioned(
            "admin",
            f"/v1/rewards/{reward['id']}",
            {"both_employed": True, "note": "هر دو هنوز در شرکت هستند."},
            post=f"/v1/rewards/{reward['id']}/confirm-employment",
        )
    sina = by_referral[r["sina"]]
    m.versioned(
        "approver",
        f"/v1/rewards/{sina['id']}",
        {"note": "طبق قوانین"},
        post=f"/v1/rewards/{sina['id']}/approve",
    )
    batch = m.call("admin", "POST", "/v1/payroll-batches", json={})
    m.call("admin", "POST", f"/v1/payroll-batches/{batch['id']}/export")
    m.call("admin", "POST", f"/v1/payroll-batches/{batch['id']}/mark-paid", json={})


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--core", default="http://localhost:8080")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--share", default="http://localhost:8081")
    parser.add_argument("--mailpit", default="http://localhost:8025")
    parser.add_argument("--web", default="http://localhost:3000", help="the web app (redirects)")
    parser.add_argument("--password", default="Moaref-Demo-Pass-2026")
    parser.add_argument("--domain", default="moaref.localhost")
    parser.add_argument("--ops-email", default="ops@moaref.localhost", help="in CORE_STAFF_EMAILS")
    parser.add_argument(
        "--env",
        metavar="PERSON",
        choices=PEOPLE,
        help="seed nothing; print TOKEN=… and ORG=… for that seeded person (make token)",
    )
    args = parser.parse_args()
    cfg = Config(
        args.core,
        args.api,
        args.share,
        args.mailpit,
        args.web,
        args.password,
        args.domain,
        args.ops_email,
    )
    names = {k: v[0] for k, v in STAFF.items()} | {k: v[0] for k, v in CANDIDATES.items()}

    if args.env:
        who = person(cfg, args.env, names[args.env])
        with core(cfg, who) as api:
            orgs = ok(api.get("/me")).get("orgs") or []
        org_id = next((str(o["id"]) for o in orgs if o.get("name") == ORG_NAME), "")
        if not org_id and args.env in STAFF:
            raise SystemExit(f"{who.email} is not in {ORG_NAME}; run make seed-demo")
        print(f"TOKEN={token(cfg, who)}\nORG={org_id}")
        return

    admin = person(cfg, "admin", names["admin"])
    seeded = seeded_org(cfg, admin)
    if seeded:  # one sign-in only: Core allows 30 a minute from one address
        say(f"seed skipped: {ORG_NAME} ({seeded}) already has a programme")
        return
    people = {"admin": admin} | {k: person(cfg, k, names[k]) for k in PEOPLE if k != "admin"}
    say(f"{len(people)} people signed in to Resana Core")
    org_id = organisation(cfg, people["admin"])
    install_moaref(cfg, people["admin"], org_id)
    for k, (name, role, roles, _) in STAFF.items():
        if k != "admin":
            join_org(cfg, people["admin"], org_id, people[k], name, role)
        if roles:
            product_roles(cfg, people["admin"], org_id, people[k], roles)
    ops = person(cfg, "ops", "عملیات رسانا", cfg.ops_email)
    set_plan(ops, org_id)
    for k, (_, mobile) in CANDIDATES.items():
        verify_mobile(cfg, people[k], mobile)
    say(f"{ORG_NAME} ({org_id}) is on {PLAN} with Moaref installed; candidates' mobiles verified")

    m = Moaref(cfg, people, org_id)
    program, jobs = build_programme(m)
    enrol_employees(m)
    links = share_links(m, jobs)
    extras(m, program, jobs)
    clicks = visits(m, links)
    r = referrals(m, jobs, links)
    rewards(m, r)
    say(
        f"seeded {ORG_NAME} ({org_id}): {len(jobs)} jobs, {len(EMPLOYEES)} employees, "
        f"{len(links)} links, {clicks} visits, {len(r) + 1} referrals; "
        f"sign in as admin@{cfg.domain} (password {cfg.password})"
    )


if __name__ == "__main__":
    main()
