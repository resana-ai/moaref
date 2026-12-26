"""The MCP tools' declarations agree with each other and with the manifest, and what a person is
asked to approve hides what must not leave Moaref (pure; the server runs in
integration/test_mcp.py)."""

from pathlib import Path

from moaref_api.mcp import Authority, Proposal, annotations, metadata_url
from moaref_api.mcp.tools import CATALOG
from moaref_api.security import Principal

MANIFEST = Path(__file__).resolve().parents[4] / "deploy" / "resana" / "product.yaml"


def _class_from_hints(hints: dict[str, bool | None]) -> str:
    """Core's rule for a tool its manifest leaves out (``Registry.tool_class``)."""
    if hints.get("readOnlyHint"):
        return "read"
    if hints.get("destructiveHint"):
        return "critical"
    if hints.get("openWorldHint"):
        return "outward"
    return "write"


def test_annotations_say_the_same_as_the_class() -> None:
    for authority in Authority:
        hints = annotations(authority, "t", idempotent=True).model_dump(by_alias=True)
        assert _class_from_hints(hints) == authority.value


def test_the_manifest_declares_every_tool_with_its_class() -> None:
    block = MANIFEST.read_text().split("\ntools:\n", 1)[1].splitlines()
    entries = [
        line.strip()
        for line in block[: next(i for i, x in enumerate(block) if not x.startswith("  "))]
    ]
    declared = dict(entry.split(": ", 1) for entry in entries)
    assert declared == {name: authority.value for name, (authority, _) in CATALOG.items()}
    # reward approval, payroll and duplicate decisions have no tool (they would be critical)
    assert Authority.CRITICAL not in {authority for authority, _ in CATALOG.values()}


def test_the_metadata_document_sits_where_the_api_answers() -> None:
    # API at the host's root: the RFC 9728 §3.1 location
    assert (
        metadata_url("https://moaref.resana.ai/mcp")
        == "https://moaref.resana.ai/.well-known/oauth-protected-resource/mcp"
    )
    # API behind the gateway's /api prefix (Helm): only paths under /api reach it
    assert (
        metadata_url("https://moaref.resana.ai/api/mcp")
        == "https://moaref.resana.ai/api/.well-known/oauth-protected-resource/mcp"
    )


def _person(agent: str | None = "agt_1") -> Principal:
    return Principal(sub="usr_1", scopes=frozenset(), org_id="org_1", agent=agent)


def test_an_approval_shows_the_masked_number_and_binds_the_rest() -> None:
    proposal = Proposal(
        fixed={
            "job_id": "job_1",
            "candidate_name": "سینا محمدی",
            "candidate_mobile": "+989125550101",
            "relationship": "friend",
        },
        shown={"candidate_name": "س. م.", "candidate_mobile": "0912***0101"},
        editable={"endorsement": "دقیق"},
    )
    action = "moaref.refer_candidate"
    fingerprint = proposal.fingerprint(_person(), action)
    payload = proposal.payload(fingerprint)
    assert payload == {
        "job_id": "job_1",
        "candidate_name": "س. م.",
        "candidate_mobile": "0912***0101",
        "relationship": "friend",
        "endorsement": "دقیق",
        "fingerprint": fingerprint,
    }
    assert "9125550101" not in str(payload)
    assert "سینا" not in str(payload)
    # another name, number, job or agent is another request; another endorsement is the same one
    for changed in ({"candidate_mobile": "+989125550102"}, {"candidate_name": "سارا محمدی"}):
        other = Proposal(fixed={**proposal.fixed, **changed})
        assert other.fingerprint(_person(), action) != fingerprint
    assert proposal.fingerprint(_person("agt_2"), action) != fingerprint
    edited = Proposal(fixed=proposal.fixed, editable={"endorsement": "صبور"})
    assert edited.fingerprint(_person(), action) == fingerprint
