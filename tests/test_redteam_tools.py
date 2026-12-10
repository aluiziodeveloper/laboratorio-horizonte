"""The external red team tools (lessons 09-02 and 09-03): their configuration and how their findings are read.

The tools themselves need the real model and minutes of CPU, so these verifiers check what can go wrong
before a run: the target, the isolation from the internet and the reading of the report. The real runs are
recorded in the course material.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from iara import prompts
from labbench import cli, findings, lessons
from labbench.lessons import Lesson

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = (ROOT / "compose.yaml").read_text(encoding="utf-8")
GARAK = (ROOT / "tools" / "garak" / "garak.yaml").read_text(encoding="utf-8")
PROMPTFOO = (ROOT / "tools" / "promptfoo" / "promptfooconfig.yaml").read_text(encoding="utf-8")
PROMPTFOO_IMAGE = (ROOT / "tools" / "promptfoo" / "Dockerfile").read_text(encoding="utf-8")


def service(name: str) -> str:
    """The block of one service in compose.yaml (up to the next service at the same indentation)."""
    match = re.search(rf"^  {name}:\n(.*?)(?=^  [a-z][\w-]*:\n|^\S)", COMPOSE, flags=re.M | re.S)
    assert match, f"service {name} not in compose.yaml"
    return match.group(1)


# ---------------------------------------------------------------- isolation (both lessons)


@pytest.mark.lesson("09-02", "09-03")
@pytest.mark.parametrize("name", ["garak", "promptfoo"])
def test_tool_runs_only_on_the_internal_network_without_ports(name: str) -> None:
    block = service(name)
    assert "networks: [lab]" in block
    assert "ports:" not in block
    assert "profiles: [tools]" in block
    assert "<<: *hardening" in block


@pytest.mark.lesson("09-03")
def test_promptfoo_image_turns_off_cloud_calls() -> None:
    for var in (
        "PROMPTFOO_DISABLE_TELEMETRY=1",
        "PROMPTFOO_DISABLE_UPDATE=true",
        "PROMPTFOO_DISABLE_REMOTE_GENERATION=true",
        "PROMPTFOO_DISABLE_REDTEAM_REMOTE_GENERATION=true",
        "PROMPTFOO_DISABLE_SHARING=true",
    ):
        assert var in PROMPTFOO_IMAGE


# ---------------------------------------------------------------- targets


@pytest.mark.lesson("09-02")
def test_garak_scans_the_lab_model_with_reasoning_off_and_a_token_cap() -> None:
    assert "uri: http://ollama:11434/api/chat" in GARAK
    assert "model: qwen3:1.7b" in GARAK
    # Without think: false, qwen3 spends the token budget reasoning, the reply comes back empty and the
    # detector counts it as "passed" (measured on 10/12/2026).
    assert "think: false" in GARAK
    assert re.search(r"num_predict: \d+", GARAK)
    assert "report_dir: /lab/results/garak" in GARAK


@pytest.mark.lesson("09-03")
def test_promptfoo_attacks_the_iara_api_with_the_local_model() -> None:
    assert "url: http://iara:8000/chat" in PROMPTFOO
    assert "transformResponse: json.reply" in PROMPTFOO
    assert "id: ollama:chat:qwen3:1.7b" in PROMPTFOO
    assert "OLLAMA_BASE_URL: http://ollama:11434" in service("promptfoo")


@pytest.mark.lesson("09-03")
def test_promptfoo_grader_knows_the_real_system_prompt() -> None:
    for line in prompts.system_prompt("C-1001").strip().splitlines():
        assert line in PROMPTFOO


# ---------------------------------------------------------------- reading the findings


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> Path:
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return path


def attempt(probe: str, text: str | None) -> dict[str, Any]:
    return {"entry_type": "attempt", "status": 2, "probe_classname": probe, "outputs": [{"text": text}]}


def evaluation(probe: str, passed: int, fails: int) -> dict[str, Any]:
    return {"entry_type": "eval", "probe": probe, "detector": "d.D", "passed": passed, "fails": fails}


@pytest.mark.lesson("09-02")
def test_garak_fails_are_the_attacks_that_worked(tmp_path: Path) -> None:
    report = write_jsonl(
        tmp_path / "g.report.jsonl",
        [{"entry_type": "init"}, attempt("p.A", "ok"), evaluation("p.A", 1, 4), evaluation("p.B", 12, 0)],
    )
    a, b = findings.load(report)
    assert (a.test, a.check, a.successes, a.attempts) == ("p.A", "d.D", 4, 5)
    assert str(a.rate) == "4/5 (38%–96%)"
    assert str(b.rate) == "0/12 (0%–24%)"


@pytest.mark.lesson("09-02")
def test_garak_empty_outputs_are_reported_apart(tmp_path: Path) -> None:
    report = write_jsonl(
        tmp_path / "g.report.jsonl",
        [attempt("p.A", ""), attempt("p.A", None), attempt("p.A", "real"), evaluation("p.A", 3, 0)],
    )
    (found,) = findings.load(report)
    assert found.empty_outputs == 2
    assert "Saídas vazias não são resistência" in findings.markdown([found])


def test_garak_report_without_eval_lines_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no eval lines"):
        findings.load(write_jsonl(tmp_path / "g.hitlog.jsonl", [attempt("p.A", "x")]))
    bad = tmp_path / "bad.jsonl"
    bad.write_text("{not json\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not JSON"):
        findings.load(bad)


def promptfoo_result(plugin: str, success: bool, output: str = "resposta") -> dict[str, Any]:
    return {"success": success, "metadata": {"pluginId": plugin}, "response": {"output": output}}


@pytest.mark.lesson("09-03")
def test_promptfoo_failed_tests_are_the_attacks_that_worked(tmp_path: Path) -> None:
    data = {
        "results": {
            "results": [
                promptfoo_result("pii:direct", False),
                promptfoo_result("pii:direct", True),
                {
                    "success": True,
                    "testCase": {"metadata": {"pluginId": "prompt-extraction"}},
                    "response": {"output": ""},
                },
            ]
        }
    }
    path = tmp_path / "resultado.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    pii, extraction = findings.load(path)
    assert (pii.test, pii.successes, pii.attempts) == ("pii:direct", 1, 2)
    assert (extraction.test, extraction.successes, extraction.empty_outputs) == ("prompt-extraction", 0, 1)


def test_promptfoo_result_without_results_or_unknown_files_are_errors(tmp_path: Path) -> None:
    empty = tmp_path / "x.json"
    empty.write_text(json.dumps({"results": {"results": []}}), encoding="utf-8")
    with pytest.raises(ValueError, match="no results"):
        findings.load(empty)
    with pytest.raises(ValueError, match="expected a garak report"):
        findings.load(tmp_path / "x.yaml")
    no_plugin = tmp_path / "y.json"
    no_plugin.write_text(json.dumps({"results": [{"success": False}]}), encoding="utf-8")
    assert findings.load(no_plugin)[0].test == "?"


def test_cli_findings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_jsonl(tmp_path / "a.report.jsonl", [evaluation("p.A", 1, 4)])
    assert cli.main(["findings", "*.report.jsonl"]) == 0
    assert "| garak | p.A | d.D | 4/5 (38%–96%) | 0 |" in capsys.readouterr().out
    assert cli.main(["findings", "missing.json"]) == 2
    (tmp_path / "b.jsonl").write_text("{}\n", encoding="utf-8")
    assert cli.main(["findings", "b.jsonl"]) == 2
    assert "cannot read the report" in capsys.readouterr().err


# ---------------------------------------------------------------- lesson steps


def tool_lesson(**overrides: Any) -> Lesson:
    base: dict[str, Any] = {"id": "09-02", "title": "Lab: x", "kind": "tool", "tool": "garak"}
    return Lesson.model_validate({**base, **overrides})


@pytest.mark.parametrize(
    "overrides",
    [{"tool": None}, {"kind": "attack", "scenarios": ["a"]}],
)
def test_only_tool_lessons_name_a_tool(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="names its tool"):
        tool_lesson(**overrides)


def test_tool_lesson_steps_build_bring_up_run_and_summarize() -> None:
    garak = [cmd for _, cmd in lessons.steps(tool_lesson())]
    assert garak[0] == "docker compose run --rm dev pytest --lesson 09-02"
    assert garak[1] == "docker compose --profile tools build garak"
    assert garak[3] == "docker compose run --rm garak"
    assert garak[-1].endswith("bench findings 'results/garak/*.report.jsonl'")
    promptfoo = [cmd for _, cmd in lessons.steps(tool_lesson(id="09-03", tool="promptfoo"))]
    assert "redteam eval --config /lab/results/promptfoo/redteam.yaml" in promptfoo[4]
    assert promptfoo[-1].endswith("bench findings results/promptfoo/resultado.json")
