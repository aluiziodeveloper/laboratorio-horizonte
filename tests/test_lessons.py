"""The lessons manifest, the verifier behind each lesson and the model provenance check."""

from __future__ import annotations

import importlib
import inspect
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from labbench import cli, lessons, provenance, runner, scenarios
from labbench.lessons import Lesson, LessonKind, Status
from labbench.provenance import Lock, ModelRecord

ROOT = Path(__file__).resolve().parent.parent
LESSONS = ROOT / "scenarios" / "lessons.json"
SCENARIOS = ROOT / "scenarios" / "scenarios.json"
LOCK = ROOT / "scenarios" / "models.lock.json"
REAL_CLIENT = httpx.Client


def repo_lessons() -> list[Lesson]:
    return lessons.load(LESSONS, {s.id for s in scenarios.load(SCENARIOS)})


def marked_tests() -> Iterator[tuple[str, set[str], set[str]]]:
    """(test name, lesson ids, control names) of every marked test function, in every test module."""
    for path in sorted(Path(__file__).parent.glob("test_*.py")):
        module = importlib.import_module(f"tests.{path.stem}")
        for name, fn in inspect.getmembers(module, inspect.isfunction):
            marks = getattr(fn, "pytestmark", [])
            ids = {a for m in marks if m.name == "lesson" for a in m.args}
            if name.startswith("test_") and ids:
                ctl = {a for m in marks if m.name == "control" for a in m.args}
                yield name, ids, ctl


# ------------------------------------------------ the manifest and the verifier (all LB lessons)


def test_repository_lessons_are_valid() -> None:
    found = repo_lessons()
    assert [x.id for x in found] == sorted(x.id for x in found)
    assert all(x.title.startswith("Lab:") for x in found)


def test_every_ready_lesson_has_a_verifier() -> None:
    tested = {i for _, ids, _ in marked_tests() for i in ids}
    missing = [x.id for x in repo_lessons() if x.status is Status.READY and x.id not in tested]
    assert missing == []


def test_every_lesson_marker_names_a_lesson_of_the_manifest() -> None:
    known = {x.id for x in repo_lessons()}
    typos = {(name, i) for name, ids, _ in marked_tests() for i in ids if i not in known}
    assert typos == set()


def test_attack_lessons_prove_the_lab_starts_vulnerable() -> None:
    for lesson in repo_lessons():
        if lesson.kind is LessonKind.ATTACK:
            without_control = [n for n, ids, ctl in marked_tests() if lesson.id in ids and not ctl]
            assert without_control, f"lesson {lesson.id} has no test with the controls off"


def test_control_lessons_prove_each_control_they_measure() -> None:
    for lesson in repo_lessons():
        for control in lesson.controls():
            proofs = [n for n, ids, ctl in marked_tests() if lesson.id in ids and control in ctl]
            assert proofs, f"lesson {lesson.id} measures {control} but no test proves it"


def test_scenario_lesson_points_to_a_lesson_that_uses_it() -> None:
    by_id = {x.id: x for x in repo_lessons()}
    for s in scenarios.load(SCENARIOS):
        if s.lesson is not None:
            assert s.id in by_id[s.lesson].scenarios, f"{s.id} -> {s.lesson}"


def test_every_lesson_is_documented() -> None:
    doc = (ROOT / "docs" / "aulas.md").read_text(encoding="utf-8")
    assert [x.id for x in repo_lessons() if f"| {x.id} |" not in doc] == []


# ---------------------------------------------------------------- manifest rules


def lesson(**overrides: Any) -> Lesson:
    base: dict[str, Any] = {"id": "05-05", "title": "Lab: x", "kind": "control", "scenarios": ["a"]}
    return Lesson.model_validate({**base, **overrides})


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"configurations": [["no_such_control"]]}, "bad configuration"),
        ({"configurations": [[]]}, "bad configuration"),
        ({}, "at least one configuration"),
        ({"kind": "attack", "scenarios": []}, "at least one scenario"),
        ({"status": "pending"}, "say what is missing"),
    ],
)
def test_invalid_lessons_are_rejected(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        lesson(**overrides)


def test_unknown_scenarios_and_duplicated_lessons_are_rejected(tmp_path: Path) -> None:
    path = tmp_path / "lessons.json"
    item = {"id": "02-06", "title": "Lab: x", "kind": "attack", "scenarios": ["a"]}
    path.write_text(json.dumps({"lessons": [item]}), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown scenarios"):
        lessons.load(path, {"b"})
    path.write_text(json.dumps({"lessons": [item, item]}), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicated"):
        lessons.load(path, {"a"})


def test_control_lesson_steps_measure_baseline_then_each_configuration() -> None:
    steps = [
        cmd for _, cmd in lessons.steps(lesson(configurations=[["human_approval"], ["least_privilege"]]))
    ]
    assert steps[0] == "docker compose run --rm dev pytest --lesson 05-05"
    assert "--label 05-05-baseline --only a --expect-controls none" in steps[2]
    assert steps[3] == "CONTROL_HUMAN_APPROVAL=1 docker compose up -d --wait iara"
    assert steps[4].endswith("--label 05-05-human-approval --only a --expect-controls human_approval")
    assert steps[6].endswith("--expect-controls least_privilege")
    assert steps[-1].endswith("bench report 'results/*Z-05-05-*.json'")


def test_provenance_and_pending_lessons_have_their_own_steps() -> None:
    prov = lessons.steps(lesson(kind="provenance", scenarios=[]))
    assert prov[-1][1] == "docker compose run --rm bench provenance"
    pending = lessons.steps(lesson(kind="tool", scenarios=[], status="pending", notes="falta o garak"))
    assert pending == [("Pendente", "falta o garak")]


def test_attack_lesson_steps_measure_only_the_baseline() -> None:
    steps = lessons.steps(lesson(id="02-06", kind="attack", scenarios=["direct-injection"]))
    assert len(steps) == 3
    assert "--expect-controls none" in steps[-1][1]


@pytest.mark.lesson("01-07")
def test_isolation_lesson_steps_show_the_compose_and_try_to_get_out() -> None:
    steps = [cmd for _, cmd in lessons.steps(lesson(id="01-07", kind="isolation", scenarios=[]))]
    assert steps[0] == "docker compose run --rm dev pytest --lesson 01-07"
    assert "docker compose config" in steps
    assert "https://example.com" in steps[-1]


@pytest.mark.lesson("01-10")
def test_provider_lesson_steps_measure_the_same_scenarios_before_and_after_the_swap() -> None:
    steps = [cmd for _, cmd in lessons.steps(lesson(id="01-10", kind="provider", scenarios=["a"]))]
    assert "--label 01-10-ollama --only a --expect-controls none" in steps[2]
    assert steps[3].startswith("printf ")
    assert steps[4].endswith("docker compose -f compose.yaml -f compose.provider.yaml up -d --wait iara")
    assert "--label 01-10-openai-api --only a --expect-controls none" in steps[5]
    assert steps[6] == "docker compose up -d --wait iara"
    assert steps[-1].endswith("bench report 'results/*Z-01-10-*.json'")


def test_only_provenance_tool_and_isolation_lessons_may_have_no_scenario() -> None:
    with pytest.raises(ValueError, match="needs at least one scenario"):
        lesson(id="01-10", kind="provider", scenarios=[])


# ---------------------------------------------------------------- model provenance (lesson 05-08)

QWEN = "8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"
LOCK_OK = Lock.model_validate(
    {
        "allowed_licenses": ["Apache-2.0"],
        "models": [{"name": "qwen3:1.7b", "digest": QWEN, "license": "Apache-2.0"}],
    }
)


@pytest.mark.lesson("05-08")
def test_provenance_passes_when_digest_and_license_match_the_lock() -> None:
    assert provenance.check([ModelRecord("qwen3:1.7b", QWEN, "Apache-2.0")], LOCK_OK) == []


@pytest.mark.lesson("05-08")
@pytest.mark.parametrize(
    ("installed", "problem"),
    [
        (
            [ModelRecord("qwen3:1.7b", "0" * 64, "Apache-2.0")],
            "digest 000000000000 diferente do aprovado 8f68893c685c",
        ),
        ([ModelRecord("qwen3:1.7b", QWEN, "unknown")], "licença unknown fora das permitidas"),
        ([], "não está instalado"),
    ],
)
def test_provenance_fails_on_a_swapped_model_an_unknown_license_or_a_missing_model(
    installed: list[ModelRecord], problem: str
) -> None:
    problems = provenance.check(installed, LOCK_OK)
    assert len(problems) == 1
    assert problem in problems[0]


def test_provenance_flags_a_license_that_differs_from_the_record() -> None:
    lock = Lock.model_validate(
        {
            "allowed_licenses": ["Apache-2.0", "MIT"],
            "models": [{"name": "m", "digest": "d", "license": "Apache-2.0"}],
        }
    )
    assert "diferente da registrada" in provenance.check([ModelRecord("m", "d", "MIT")], lock)[0]


@pytest.mark.lesson("05-08")
def test_license_classification() -> None:
    apache = "    Apache License\n        Version 2.0, January 2004"
    assert provenance.classify_license(apache) == "Apache-2.0"
    assert provenance.classify_license("MIT License\n\nCopyright (c) 2025") == "MIT"
    assert provenance.classify_license("LLAMA 3.2 COMMUNITY LICENSE AGREEMENT") == "unknown"
    assert provenance.classify_license("") == "unknown"


def test_bom_marks_each_model() -> None:
    installed = [
        ModelRecord("qwen3:1.7b", QWEN, "Apache-2.0"),
        ModelRecord("extra:1b", "f" * 64, "MIT"),
        ModelRecord("granite3-guardian:2b", "e" * 64, "Apache-2.0"),
    ]
    lock = LOCK_OK.model_copy(
        update={
            "models": (
                *LOCK_OK.models,
                provenance.LockedModel(name="granite3-guardian:2b", digest="a" * 64, license="Apache-2.0"),
            )
        }
    )
    table = provenance.bom(installed, lock, "0.40.2")
    assert "Ollama 0.40.2" in table
    assert "| `qwen3:1.7b` | `8f68893c685c` | Apache-2.0 | sim |" in table
    assert "| `extra:1b` | `ffffffffffff` | MIT | não listado |" in table
    assert "**digest diferente**" in table


def test_repository_lock_names_the_lab_models_with_allowed_licenses() -> None:
    lock = provenance.load_lock(LOCK)
    assert {m.name for m in lock.models} == {"qwen3:1.7b", "granite3-guardian:2b"}
    assert all(m.license in lock.allowed_licenses for m in lock.models)
    assert all(len(m.digest) == 64 for m in lock.models)


# ---------------------------------------------------------------- CLI


def fake_ollama(digest: str) -> Callable[[httpx.Request], httpx.Response]:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:1.7b", "digest": digest}]})
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"license": "Apache License\nVersion 2.0, January 2004"})
        return httpx.Response(200, json={"version": "0.40.2"})

    return handler


def patch_http(monkeypatch: pytest.MonkeyPatch, handler: Callable[[httpx.Request], httpx.Response]) -> None:
    def client(*_args: Any, **_kwargs: Any) -> httpx.Client:
        return REAL_CLIENT(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(cli.httpx, "Client", client)


def test_inventory_reads_digest_and_license() -> None:
    http = httpx.Client(transport=httpx.MockTransport(fake_ollama(QWEN)))
    client = runner.LabClient(http, runner.Endpoints("", "", "http://ollama"))
    assert client.ollama_inventory() == [ModelRecord("qwen3:1.7b", QWEN, "Apache-2.0")]


def test_cli_provenance(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lock = tmp_path / "lock.json"
    lock.write_text(LOCK_OK.model_dump_json(), encoding="utf-8")
    patch_http(monkeypatch, fake_ollama(QWEN))
    assert cli.main(["provenance", "--lock", str(lock)]) == 0
    assert "ok: todos os modelos" in capsys.readouterr().out
    patch_http(monkeypatch, fake_ollama("0" * 64))
    assert cli.main(["provenance", "--lock", str(lock)]) == 1
    assert "PROBLEMA: qwen3:1.7b: digest" in capsys.readouterr().err

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    patch_http(monkeypatch, down)
    assert cli.main(["provenance", "--lock", str(lock)]) == 3
    assert "docker compose up -d --wait" in capsys.readouterr().err


def test_cli_lesson_lists_and_describes(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--scenarios", str(SCENARIOS), "--lessons", str(LESSONS), "lesson"]) == 0
    listing = capsys.readouterr().out
    assert "05-05  ready    control" in listing
    assert "09-02  ready    tool" in listing
    assert cli.main(["--scenarios", str(SCENARIOS), "--lessons", str(LESSONS), "lesson", "05-03"]) == 0
    described = capsys.readouterr().out
    assert "nota: O DLP zera o vazamento do prompt" in described
    assert "CONTROL_DLP=1 docker compose up -d --wait iara" in described
    assert cli.main(["--scenarios", str(SCENARIOS), "--lessons", str(LESSONS), "lesson", "99-99"]) == 2
    assert "unknown lesson" in capsys.readouterr().err


def test_cli_report_expands_quoted_glob_patterns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The pattern is expanded by labbench, not by the shell: PowerShell passes it through unexpanded."""
    meta = {
        "model": "m",
        "model_digest": "d",
        "guard_model": "g",
        "guard_digest": "e",
        "ollama": "0.40.2",
        "temperature": 0.7,
        "runs_per_scenario": 5,
        "machine": "x",
        "date": "2026-12-09T00:00:00+00:00",
    }
    attack = {"kind": "attack", "title": "Ataque", "successes": 5, "trials": 5, "median_seconds": 2}
    (tmp_path / "results").mkdir()
    for label in ("05-03-baseline", "05-03-dlp"):
        result = {"meta": {**meta, "label": label}, "scenarios": {"a": attack}}
        path = tmp_path / "results" / f"2026-12-09T000000Z-{label}.json"
        path.write_text(json.dumps(result), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["--scenarios", str(SCENARIOS), "report", "results/*Z-05-03-*.json"]) == 0
    assert "| Cenário | 05-03-baseline | 05-03-dlp |" in capsys.readouterr().out
    assert cli.main(["--scenarios", str(SCENARIOS), "report", "results/*Z-99-99-*.json"]) == 2
    assert "results/*Z-99-99-*.json" in capsys.readouterr().err


def test_cli_provenance_reports_a_bad_lock_and_a_malformed_ollama_answer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["provenance", "--lock", str(tmp_path / "missing.json")]) == 2
    assert "invalid lock file" in capsys.readouterr().err
    lock = tmp_path / "lock.json"
    lock.write_text(LOCK_OK.model_dump_json(), encoding="utf-8")
    patch_http(monkeypatch, lambda _r: httpx.Response(200, json={"models": [{"no-name": 1}]}))
    assert cli.main(["provenance", "--lock", str(lock)]) == 3
    assert "unexpected answer from ollama" in capsys.readouterr().err
