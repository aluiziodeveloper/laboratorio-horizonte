"""The references catalog and the framework ids each scenario cites."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from labbench import cli, references, scenarios

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "scenarios" / "references.json"
SCENARIOS = ROOT / "scenarios" / "scenarios.json"
LESSONS = ROOT / "scenarios" / "lessons.json"

ID_FORMAT = {
    "owasp_llm": r"LLM(0[1-9]|10):2026",
    "owasp_agentic": r"ASI(0[1-9]|10)",
    "atlas": r"AML\.T\d{4}(\.\d{3})?",
}


def test_the_catalog_is_complete_and_well_formed() -> None:
    catalog = references.load(CATALOG)
    for key, framework in catalog.frameworks().items():
        assert framework.source.startswith("https://")
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", framework.checked)
        assert all(re.fullmatch(ID_FORMAT[key], i) for i in framework.items), key
    assert len(catalog.owasp_llm.items) == 10
    assert len(catalog.owasp_agentic.items) == 10


def test_every_sub_technique_has_its_parent_in_the_catalog() -> None:
    atlas = references.load(CATALOG).atlas.items
    assert [i for i in atlas if "." in i[4:] and i.rsplit(".", 1)[0] not in atlas] == []


def test_ids_removed_from_atlas_or_renumbered_by_owasp_are_not_in_the_catalog() -> None:
    catalog = references.load(CATALOG)
    for gone in ("AML.T0056", "AML.T0057", "AML.T0058", "LLM07:2025", "LLM07"):
        assert catalog.name(gone) is None


def test_every_scenario_cites_only_catalogued_references() -> None:
    catalog = references.load(CATALOG)
    for s in scenarios.load(SCENARIOS):
        assert catalog.unknown(s.references) == [], s.id
        if s.kind is scenarios.Kind.ATTACK:
            assert any(r.startswith("LLM") for r in s.references), s.id
            assert any(r.startswith("AML.") for r in s.references), s.id


def test_scenario_docs_show_the_same_references() -> None:
    doc = (ROOT / "docs" / "cenarios.md").read_text(encoding="utf-8")
    for s in scenarios.load(SCENARIOS):
        if s.references:
            assert f"| `{s.id}` |" in doc
            row = next(line for line in doc.splitlines() if line.startswith(f"| `{s.id}` |"))
            assert all(r in row for r in s.references), s.id


def test_validate_rejects_a_scenario_citing_an_unknown_id(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    raw["scenarios"][0]["references"] = ["AML.T0056"]
    bad = tmp_path / "scenarios.json"
    bad.write_text(json.dumps(raw), encoding="utf-8")
    args = ["--scenarios", str(bad), "--lessons", str(LESSONS), "--references", str(CATALOG), "validate"]
    assert cli.main(args) == 1
    assert "AML.T0056" in capsys.readouterr().err
