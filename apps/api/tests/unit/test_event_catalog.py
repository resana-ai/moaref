"""The JSON Schemas of Moaref's public events (attached to releases, used by consumers)."""

import json
from pathlib import Path
from typing import Any

import jsonschema

from moaref_api.events import catalog
from moaref_api.events.handlers import HANDLERS, PARTNER_TOPICS


def test_event_catalog_writes_json_schemas(tmp_path: Path) -> None:
    catalog.main(str(tmp_path))
    written = sorted(p.name for p in tmp_path.iterdir())
    assert written == sorted(f"{name}.json" for name in catalog.EVENTS)
    schema = json.loads((tmp_path / "moaref.referral.status_changed.json").read_text())
    assert "from" in schema["properties"]["data"]["properties"]
    assert schema["properties"]["type"]["const"] == "moaref.referral.status_changed"
    for path in tmp_path.iterdir():
        data = json.loads(path.read_text())["properties"]["data"]["properties"]
        assert not {"name", "mobile", "email", "amount", "amount_irr"} & set(data), path.name


CONTRACTS = Path(__file__).resolve().parents[4] / "contracts" / "events"


def test_published_schemas_are_valid_and_resolve_every_ref() -> None:
    """Consumers validate whole CloudEvents: every ``$ref`` must resolve from the root."""
    for path in sorted(CONTRACTS.glob("moaref.*.json")):
        schema = json.loads(path.read_text())
        jsonschema.Draft202012Validator.check_schema(schema)
        refs = _refs(schema)
        for ref in refs:
            assert ref.startswith("#/$defs/"), (path.name, ref)
            assert ref.removeprefix("#/$defs/") in schema.get("$defs", {}), (path.name, ref)
        # the committed copy is what ``make events`` writes
        assert schema == catalog.schema_for(path.stem, catalog.EVENTS[path.stem]), path.name


def test_every_partner_event_handled_has_the_partners_contract() -> None:
    """Moaref handles a Kadr, Fori or Pazira event only as that product's published contract
    describes it (copied into contracts/events/consumed/, with its provenance)."""
    handled = {t for t in HANDLERS if t.split(".", 1)[0] in PARTNER_TOPICS}
    consumed = {p.stem for p in (CONTRACTS / "consumed").glob("*.json")}
    assert handled == consumed
    for name in sorted(consumed):
        schema = json.loads((CONTRACTS / "consumed" / f"{name}.json").read_text())
        assert schema.get("$comment"), name  # where it was copied from
        data = schema["properties"]["data"] if "data" in schema.get("properties", {}) else schema
        jsonschema.Draft202012Validator.check_schema(data)
        assert all(r.removeprefix("#/$defs/") in data.get("$defs", {}) for r in _refs(data)), name


def _refs(node: Any) -> list[str]:
    if isinstance(node, dict):
        own = [node["$ref"]] if isinstance(node.get("$ref"), str) else []
        return own + [r for value in node.values() for r in _refs(value)]
    if isinstance(node, list):
        return [r for value in node for r in _refs(value)]
    return []
