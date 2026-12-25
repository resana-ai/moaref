"""Tokens are verified against Resana Core's keys (its JWKS): issuer, audience and signature;
relations come from Core's authorisation."""

import asyncio
import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI

from moaref_api.errors import Problem
from moaref_api.security import Principal, decode_token, ensure_relation, principal_from_claims

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_a_token_from_core_is_accepted(app: FastAPI, people: Any) -> None:
    person = people.person("usr_member")
    token = await asyncio.to_thread(people.core.token, person, "openid profile moaref.me:read")
    claims = await decode_token(token)
    principal = principal_from_claims(claims, token, people.org("org_test"))
    assert principal.sub == people.uid("usr_member")
    assert "moaref.me:read" in principal.scopes
    assert not principal.is_agent


async def test_an_agent_token_carries_the_agent(app: FastAPI, people: Any) -> None:
    person = people.person("usr_member")
    token = await asyncio.to_thread(
        people.core.token, person, "openid profile moaref.me:read", agent=True
    )
    principal = principal_from_claims(await decode_token(token), token, None)
    assert principal.is_agent
    assert principal.agent is not None
    assert principal.agent.endswith(people.core.agent_client())  # "agt_<client id>"


async def test_tokens_for_other_audiences_or_keys_are_refused(app: FastAPI, people: Any) -> None:
    # Core's own token for another product's service account: right issuer, wrong audience
    other = await asyncio.to_thread(people.core.service_token, "fori-api", "platform")
    with pytest.raises(Problem) as wrong_audience:
        await decode_token(other)
    assert wrong_audience.value.status == 401
    assert wrong_audience.value.slug == "invalid-token"
    # a token someone signed with a key of their own, claiming to be Core
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    forged = jwt.encode(
        {"sub": "usr_x", "iss": people.core.url, "aud": "moaref", "iat": now, "exp": now + 300},
        key,
        algorithm="RS256",
        headers={"kid": jwt.get_unverified_header(other).get("kid", "core")},
    )
    with pytest.raises(Problem) as forged_key:
        await decode_token(forged)
    assert forged_key.value.slug == "invalid-token"


async def test_relations_come_from_core_authz(app: FastAPI, people: Any) -> None:
    platform = app.state.platform
    org = people.org("org_test")
    owner = Principal(sub=people.uid("usr_admin"), scopes=frozenset(), org_id=org)
    member = Principal(sub=people.uid("usr_member"), scopes=frozenset(), org_id=org)
    assert await ensure_relation(platform, owner, "owner", "admin") in {"owner", "admin"}
    with pytest.raises(Problem) as forbidden:
        await ensure_relation(platform, member, "owner")
    assert forbidden.value.status == 403
    with pytest.raises(Problem) as no_org:
        await ensure_relation(
            platform, Principal(sub=member.sub, scopes=frozenset(), org_id=None), "member"
        )
    assert no_org.value.slug == "org-required"
