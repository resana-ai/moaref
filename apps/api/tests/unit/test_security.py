"""Claims to a principal: scopes, the organisation header and agents (pure; tokens themselves
are verified against Core's keys in integration/test_security_core.py)."""

import pytest

from moaref_api.errors import Problem
from moaref_api.security import principal_from_claims


def test_claims_become_a_principal() -> None:
    principal = principal_from_claims(
        {"sub": "usr_1", "scope": "a:read b:write", "name": "نگار"}, "secret-token-value", "org_1"
    )
    assert principal.sub == "usr_1"
    assert principal.scopes == {"a:read", "b:write"}
    assert principal.org_id == "org_1"
    assert principal.subject == "user:usr_1"
    assert not principal.is_agent
    assert "secret-token-value" not in repr(principal)


def test_agent_tokens_are_recognised() -> None:
    principal = principal_from_claims(
        {"sub": "usr_1", "scope": ["x"], "act": {"sub": "agt_jooya"}}, "t", None
    )
    assert principal.agent == "agt_jooya"
    assert principal.is_agent


def test_core_gateway_tokens_name_the_agent_run_and_organisation() -> None:
    """Core's MCP gateway calls with a delegated token: the person, the organisation it is bound
    to and ``act = {sub: resana-core, run, agent}``."""
    claims = {
        "sub": "usr_1",
        "scope": "moaref.me:write",
        "act": {"sub": "resana-core", "run": "run_7", "agent": "agt_cl_1"},
        "agent_id": "agt_cl_1",
        "org_id": "org_1",
        "token_type": "exchanged",
    }
    principal = principal_from_claims(claims, "t", None)
    assert principal.org_id == "org_1"  # Core sends no organisation header
    assert principal.agent == "agt_cl_1"
    assert principal.run_id == "run_7"
    assert principal.via_core
    assert principal_from_claims(claims, "t", "org_1").org_id == "org_1"
    with pytest.raises(Problem) as elsewhere:
        principal_from_claims(claims, "t", "org_2")
    assert (elsewhere.value.status, elsewhere.value.slug) == (403, "org-mismatch")


def test_a_token_a_client_exchanged_itself_is_not_the_gateways() -> None:
    """Only the gateway names the agent in ``act``: a client that exchanges its own token gets
    ``agent_id`` and its own ``act`` nested, and Moaref keeps its ledger itself."""
    claims = {
        "sub": "usr_1",
        "scope": "moaref.me:write",
        "act": {"sub": "resana-core", "run": None, "agent": None, "act": {"sub": "agt_cl_2"}},
        "agent_id": "agt_cl_2",
        "org_id": "org_1",
    }
    principal = principal_from_claims(claims, "t", None)
    assert principal.agent == "agt_cl_2"
    assert principal.run_id is None
    assert not principal.via_core
