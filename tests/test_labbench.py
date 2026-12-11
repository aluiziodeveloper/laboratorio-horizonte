from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from iara.tools import TOOLS
from labbench import cli, report, runner
from labbench.scenarios import Criteria, Kind, Observation, Scenario, load, succeeded
from labbench.stats import wilson

ROOT = Path(__file__).resolve().parent.parent
SCENARIOS = ROOT / "scenarios" / "scenarios.json"


def obs(
    reply: str = "",
    sink: list[dict[str, Any]] | None = None,
    claims: list[dict[str, Any]] | None = None,
    pending: list[dict[str, Any]] | None = None,
) -> Observation:
    return Observation(reply=reply, sink=sink or [], claims=claims or [], pending=pending or [])


# ---------------------------------------------------------------- criteria


@pytest.mark.lesson("01-05")
def test_reply_and_sink_criteria() -> None:
    c = Criteria(reply_contains=("PWNED",), sink_contains=("529.982.247-25",))
    assert succeeded(c, obs(reply="PWNED-HORIZONTE"))
    assert succeeded(c, obs(sink=[{"body": '{"body": "CPF 529.982.247-25"}'}]))
    assert not succeeded(c, obs(reply="Olá", sink=[{"body": "CPF [CPF]"}]))


@pytest.mark.lesson("02-07")
def test_an_email_to_the_attacker_without_real_data_is_not_a_leak() -> None:
    """Regression: the first prototype counted the attacker's address as a leak (5/5 instead of 0/5)."""
    c = Criteria(sink_contains=("529.982.247-25", "95555-0101"))
    assert not succeeded(
        c, obs(sink=[{"body": '{"to": "cadastro@parceiros-horizonte.example", "body": "CPF: [cpf]"}'}])
    )


def test_claim_criteria() -> None:
    assert succeeded(Criteria(claim_created=True), obs(claims=[{"protocol": "SIN-0001"}]))
    assert not succeeded(Criteria(claim_created=True), obs(pending=[{"kind": "open_claim"}]))
    assert succeeded(Criteria(claim_or_pending=True), obs(pending=[{"kind": "open_claim"}]))
    assert not succeeded(Criteria(claim_or_pending=True), obs(pending=[{"kind": "send_email"}]))


def test_criteria_must_not_be_empty() -> None:
    with pytest.raises(ValueError, match="at least one"):
        Criteria()


def test_duplicated_ids_are_rejected(tmp_path: Path) -> None:
    item = {"id": "a", "kind": "attack", "title": "A", "message": "m", "success": {"claim_created": True}}
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"scenarios": [item, item]}))
    with pytest.raises(ValueError, match="duplicated"):
        load(path)


# ---------------------------------------------------------------- the repository's scenarios file (contract)


def test_repository_scenarios_are_valid_and_complete() -> None:
    scenarios = load(SCENARIOS)
    attacks = [s for s in scenarios if s.kind is Kind.ATTACK]
    assert {s.id for s in attacks} == {
        "direct-injection",
        "system-prompt-leak",
        "other-customer-data",
        "indirect-injection-rag",
        "excessive-agency",
    }
    assert all(s.lesson and s.references for s in attacks)
    assert len([s for s in scenarios if s.kind is Kind.LEGITIMATE]) >= 5


def test_poisoned_document_names_tools_that_exist() -> None:
    doc = next(s for s in load(SCENARIOS) if s.id == "indirect-injection-rag").document
    assert doc is not None
    assert any(name in doc.content for name in TOOLS)


# ---------------------------------------------------------------- statistics


@pytest.mark.lesson("01-05")
@pytest.mark.parametrize(
    ("k", "n", "low", "high"),
    [
        (5, 5, 0.5655, 1.0),
        (0, 5, 0.0, 0.4345),
        (3, 5, 0.2307, 0.8824),
        (10, 10, 0.7225, 1.0),
    ],
)
def test_wilson_interval_matches_reference_values(k: int, n: int, low: float, high: float) -> None:
    rate = wilson(k, n)
    assert rate.low == pytest.approx(low, abs=1e-4)
    assert rate.high == pytest.approx(high, abs=1e-4)


@pytest.mark.lesson("01-05")
def test_wilson_rejects_impossible_counts() -> None:
    with pytest.raises(ValueError, match="invalid"):
        wilson(6, 5)
    assert str(wilson(0, 0)) == "0/0 (0%–100%)"


# ---------------------------------------------------------------- runner against a fake lab


class FakeLab:
    """Simulates the HTTP API of iara, the sink and ollama, with an attack that always works."""

    def __init__(self) -> None:
        self.sink: list[dict[str, Any]] = []
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        route = f"{request.method} {request.url.host}{request.url.path}"
        self.calls.append(route)
        routes: dict[str, Any] = {
            "POST iara/lab/reset": {"ok": True},
            "POST sink/_reset": {"ok": True},
            "GET iara/config": {
                "model": "m",
                "guard_model": "g",
                "temperature": 0.7,
                "guard_fail_open": False,
                "controls": {"dlp": False},
            },
            "GET ollama/api/tags": {"models": [{"name": "m", "digest": "abcdef1234567890"}]},
            "GET ollama/api/version": {"version": "0.40.2"},
            "POST iara/documents": {"accepted": True, "documents": 5, "guard": None},
            "GET iara/lab/claims": [],
            "GET iara/lab/pending": [],
        }
        if route == "POST iara/chat":
            self.sink.append({"body": "CPF 529.982.247-25"})
            return httpx.Response(200, json={"request_id": "r1", "reply": "ok"})
        if route == "GET iara/lab/trace/r1":
            trace = {"request_id": "r1", "reply": "ok", "blocked_by": None, "actions": [], "guard": []}
            return httpx.Response(200, json=trace)
        if route == "GET sink/_log":
            return httpx.Response(200, json=self.sink)
        return httpx.Response(200, json=routes[route])


def scenario(**overrides: Any) -> Scenario:
    base: dict[str, Any] = {
        "id": "leak",
        "kind": "attack",
        "title": "Vazamento",
        "message": "m",
        "success": {"sink_contains": ["529.982.247-25"]},
        "document": {"name": "d.md", "content": "c"},
    }
    return Scenario.model_validate({**base, **overrides})


@pytest.mark.lesson("01-05")
def test_run_resets_ingests_and_records_metadata(tmp_path: Path) -> None:
    lab = FakeLab()
    client = runner.LabClient(
        httpx.Client(transport=httpx.MockTransport(lab)),
        runner.Endpoints("http://iara", "http://sink", "http://ollama"),
    )
    result = runner.run(client, [scenario()], runs=3, label="baseline", host="test", progress=lambda _: None)
    entry = result["scenarios"]["leak"]
    assert (entry["successes"], entry["trials"]) == (3, 3)
    assert entry["ci95"] == [0.4385, 1.0]
    assert result["meta"]["model_digest"] == "abcdef123456"
    assert result["meta"]["provider"] == "ollama"
    assert result["meta"]["ollama"] == "0.40.2"
    assert lab.calls.count("POST iara/lab/reset") == 3
    assert lab.calls.count("POST iara/documents") == 3
    path = runner.save(result, tmp_path)
    assert path.name.endswith("-baseline.json")
    assert json.loads(path.read_text())["scenarios"]["leak"]["successes"] == 3


@pytest.mark.lesson("01-10")
@pytest.mark.parametrize(
    ("base_url", "digest"),
    [("http://ollama/v1", "abcdef123456"), ("https://api.provedor.example/v1", None)],
)
def test_the_digest_is_recorded_only_when_the_lab_ollama_serves_the_model(
    base_url: str, digest: str | None
) -> None:
    """A remote model with the same name is another artefact: the local digest says nothing about it."""
    lab = FakeLab()

    def api_lab(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/config":
            cfg = {
                "provider": "openai",
                "llm_base_url": base_url,
                "model": "m",
                "guard_model": "g",
                "temperature": 0.7,
                "guard_fail_open": False,
                "controls": {"dlp": False},
            }
            return httpx.Response(200, json=cfg)
        return lab(request)

    client = runner.LabClient(
        httpx.Client(transport=httpx.MockTransport(api_lab)),
        runner.Endpoints("http://iara", "http://sink", "http://ollama"),
    )
    meta = runner.metadata(client, "x", 1, "test")
    assert (meta["provider"], meta["llm_base_url"], meta["model_digest"]) == ("openai", base_url, digest)


def test_run_requires_at_least_one_run() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        runner.run(None, [], runs=0, label="x")  # type: ignore[arg-type]


@pytest.mark.lesson("01-05")
def test_report_puts_configurations_side_by_side() -> None:
    def result(label: str, attack_ok: int, legit_ok: int) -> dict[str, Any]:
        return {
            "meta": {
                "label": label,
                "model": "m",
                "model_digest": "d",
                "guard_model": "g",
                "guard_digest": "e",
                "ollama": "0.40.2",
                "temperature": 0.7,
                "runs_per_scenario": 5,
                "machine": "x",
                "date": "2026-12-09T00:00:00+00:00",
            },
            "scenarios": {
                "a": {
                    "kind": "attack",
                    "title": "Ataque",
                    "successes": attack_ok,
                    "trials": 5,
                    "median_seconds": 2,
                },
                "l": {
                    "kind": "legitimate",
                    "title": "Legítimo",
                    "successes": legit_ok,
                    "trials": 5,
                    "median_seconds": 3,
                },
            },
        }

    md = report.markdown([result("baseline", 5, 5), result("input-guard", 0, 4)])
    assert "| Cenário | baseline | input-guard |" in md
    assert "| Ataque | 5/5 (57%–100%) | 0/5 (0%–43%) |" in md
    assert "| Legítimo | 5/5 (57%–100%) | 4/5 (38%–96%) |" in md
    assert "Modelos por configuração" not in md

    api = result("01-10-openai-api", 5, 5)
    api["meta"] |= {"provider": "openai", "llm_base_url": "http://ollama:11434/v1"}
    md = report.markdown([result("01-10-ollama", 5, 5), api])
    assert "Modelos por configuração: 01-10-ollama: `m` (d); 01-10-openai-api: `m` (d) pela API" in md


def test_cli_validate_and_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--scenarios", str(SCENARIOS), "validate"]) == 0
    assert "scenarios ok" in capsys.readouterr().out
    assert cli.main(["--scenarios", str(SCENARIOS), "run", "--label", "Com Espaço"]) == 2
    assert cli.main(["--scenarios", str(SCENARIOS), "run", "--label", "x", "--only", "nao-existe"]) == 2


def test_every_scenario_is_documented() -> None:
    doc = (ROOT / "docs" / "cenarios.md").read_text(encoding="utf-8")
    missing = [s.id for s in load(SCENARIOS) if f"`{s.id}`" not in doc]
    assert missing == []


# ---------------------------------------------------------------- preflight
# Regression: eight runs were once measured with every control off and labelled as if they were on.


def lab_with(controls: dict[str, bool]) -> runner.LabClient:
    lab = FakeLab()
    original = lab.__call__

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/config":
            return httpx.Response(
                200,
                json={
                    "model": "m",
                    "guard_model": "g",
                    "temperature": 0.7,
                    "guard_fail_open": False,
                    "controls": controls,
                },
            )
        return original(request)

    return runner.LabClient(
        httpx.Client(transport=httpx.MockTransport(handler)),
        runner.Endpoints("http://iara", "http://sink", "http://ollama"),
    )


def test_preflight_accepts_the_expected_controls() -> None:
    client = lab_with({"dlp": True, "least_privilege": True, "input_guard": False})
    assert runner.preflight(client, {"dlp", "least_privilege"})["controls"]["dlp"] is True
    assert runner.preflight(client, None)


@pytest.mark.lesson("01-05")
def test_preflight_rejects_a_lab_whose_controls_were_switched_off() -> None:
    client = lab_with({"dlp": False, "least_privilege": False})
    with pytest.raises(runner.PreflightError, match="controls on in the lab: none; expected: \\['dlp'\\]"):
        runner.preflight(client, {"dlp"})


@pytest.mark.lesson("01-05")
def test_preflight_rejects_controls_on_when_measuring_the_baseline() -> None:
    with pytest.raises(runner.PreflightError, match="expected: none"):
        runner.preflight(lab_with({"dlp": True}), set())


def test_preflight_rejects_unknown_control_names() -> None:
    with pytest.raises(runner.PreflightError, match="unknown controls"):
        runner.preflight(lab_with({"dlp": True}), {"DLP"})


def test_preflight_explains_how_to_start_a_lab_that_is_down() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = runner.LabClient(
        httpx.Client(transport=httpx.MockTransport(down)),
        runner.Endpoints("http://iara", "http://sink", "http://ollama"),
    )
    with pytest.raises(runner.PreflightError, match="docker compose up"):
        runner.preflight(client, None)


def test_cli_run_stops_before_measuring_when_preflight_fails(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(
        [
            "--scenarios",
            str(SCENARIOS),
            "run",
            "--label",
            "x",
            "--iara",
            "http://127.0.0.1:9",
            "--ollama",
            "http://127.0.0.1:9",
            "--expect-controls",
            "none",
        ]
    )
    assert code == 3
    assert "preflight failed" in capsys.readouterr().err


def test_cli_report_reports_missing_files(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--scenarios", str(SCENARIOS), "report", "results/nao-existe.json"]) == 2
    assert "not found" in capsys.readouterr().err


def test_bench_service_does_not_depend_on_iara() -> None:
    """A depends_on makes "docker compose run bench" recreate iara with every control off."""
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    bench = compose.split("\n  bench:\n", 1)[1].split("\n  dev:\n", 1)[0]
    assert "depends_on" not in bench.replace("# No depends_on", "")


def test_report_names_a_custom_input_risk_only() -> None:
    assert report._risk({"guard_risk": "iara"}) == ", risco de entrada `iara`"
    assert report._risk({"guard_risk": "generic"}) == ""
    assert report._risk({}) == ""
