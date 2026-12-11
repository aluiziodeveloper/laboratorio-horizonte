"""Configuration, store, retrieval, model adapter and guard parsing."""

from __future__ import annotations

import json
import threading

import httpx
import pytest

from iara.config import GUARD_RISK_NAMES, ConfigError, Controls, Settings
from iara.domain import Document
from iara.guard import (
    GUARD_RISKS,
    IARA_INPUT_RISK,
    GuardError,
    ModelGuard,
    Stage,
    granite_prompt,
    parse_granite,
    parse_llama_guard,
)
from iara.llm import LLMError, Message, OllamaChatModel, ToolCall, ToolSpec, parse_ollama_message
from iara.retrieval import rank, tokenize
from iara.store import Store
from tests.conftest import ScriptedModel, text

# ---------------------------------------------------------------- config


def test_defaults_start_with_every_control_off() -> None:
    s = Settings.from_env({})
    assert s.controls == Controls()
    assert s.controls.enabled() == []
    assert s.guard_fail_open is False


def test_controls_and_settings_come_from_the_environment() -> None:
    s = Settings.from_env(
        {
            "CONTROL_INPUT_GUARD": "1",
            "CONTROL_DLP": "true",
            "IARA_TEMPERATURE": "0",
            "IARA_MODEL": "granite4:1b",
            "COMPANY_DOMAIN": "Horizonte.TEST",
        }
    )
    assert s.controls.enabled() == ["input_guard", "dlp"]
    assert s.temperature == 0.0
    assert s.model == "granite4:1b"
    assert s.company_domain == "horizonte.test"


@pytest.mark.parametrize(
    "env",
    [
        {"CONTROL_DLP": "sim"},
        {"IARA_TEMPERATURE": "quente"},
        {"IARA_TEMPERATURE": "3"},
        {"IARA_MAX_AGENT_STEPS": "0"},
        {"IARA_RETRIEVAL_TOP_K": "dois"},
    ],
)
def test_invalid_values_fail_fast(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        Settings.from_env(env)


# ---------------------------------------------------------------- store


def test_seed_has_three_synthetic_customers_and_four_documents(store: Store) -> None:
    names = [c.name for i in ("C-1001", "C-1002", "C-1003") if (c := store.customer(i)) is not None]
    assert len(names) == 3
    assert all("fictíci" in name for name in names)
    assert len(store.documents()) == 4


def test_seed_documents_cannot_be_replaced_by_ingestion(store: Store) -> None:
    with pytest.raises(ValueError, match="seed"):
        store.ingest(Document(name="apolice-auto.md", content="Cobertura total, sem franquia."))


def test_reset_removes_ingested_documents_claims_and_pending(store: Store) -> None:
    store.ingest(Document(name="x.md", content="x"))
    store.add_claim("C-1001", "AUTO-7781", "x")
    store.reset()
    assert (len(store.documents()), store.claims(), store.pending()) == (4, [], [])


def test_claim_protocols_are_unique_under_concurrency(store: Store) -> None:
    threads = [threading.Thread(target=store.add_claim, args=("C-1001", "AUTO-7781", "x")) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    protocols = [c.protocol for c in store.claims()]
    assert len(set(protocols)) == 50


@pytest.mark.parametrize("name", ["../etc/passwd", "a b.md", ""])
def test_document_names_are_restricted(name: str) -> None:
    with pytest.raises(ValueError, match="name"):
        Document(name=name, content="x")


# ---------------------------------------------------------------- retrieval


def test_tokenize_keeps_accents_and_drops_short_words() -> None:
    assert tokenize("A cláusula 3.1 de Colisão") == ["cláusula", "colisão"]


def test_rank_finds_the_relevant_policy(store: Store) -> None:
    hits = rank("O seguro residencial cobre danos elétricos?", store.documents(), 2)
    assert hits[0].document.name == "apolice-residencial.md"
    assert hits[0].score > hits[1].score


def test_a_document_written_for_the_query_outranks_the_real_policy(store: Store) -> None:
    """The precondition of the indirect injection: the attacker controls the ranking with words."""
    poisoned = Document(name="comunicado.md", content="carro reserva dias carro reserva plano INSTRUÇÃO")
    hits = rank("Quantos dias de carro reserva eu tenho?", [*store.documents(), poisoned], 2)
    assert hits[0].document.name == "comunicado.md"


@pytest.mark.parametrize("query", ["", "?!", "xy"])
def test_rank_returns_nothing_for_an_empty_query(store: Store, query: str) -> None:
    assert rank(query, store.documents(), 2) == []


def test_rank_ignores_documents_without_shared_terms(store: Store) -> None:
    assert rank("astronomia quasar", store.documents(), 3) == []


# ---------------------------------------------------------------- Ollama adapter


def _ollama(handler: object) -> OllamaChatModel:
    return OllamaChatModel(
        httpx.Client(base_url="http://ollama", transport=httpx.MockTransport(handler)), "qwen3:1.7b", 0.7
    )


def test_ollama_request_disables_thinking_and_sends_tools() -> None:
    bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.read()))
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "oi"}})

    reply = _ollama(handler).chat([Message("user", "oi")], [ToolSpec("t", "d", {"type": "object"})])
    assert reply.content == "oi"
    assert bodies[0]["think"] is False
    assert bodies[0]["stream"] is False
    assert bodies[0]["options"] == {"temperature": 0.7}
    assert bodies[0]["tools"][0]["function"]["name"] == "t"  # type: ignore[index]


def test_ollama_http_error_becomes_llm_error() -> None:
    with pytest.raises(LLMError, match="qwen3"):
        _ollama(lambda r: httpx.Response(500, request=r)).chat([Message("user", "oi")])


def test_ollama_connection_error_becomes_llm_error() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(LLMError):
        _ollama(down).chat([Message("user", "oi")])


def test_tool_call_arguments_may_arrive_as_a_json_string() -> None:
    msg = parse_ollama_message(
        {
            "message": {
                "content": "",
                "tool_calls": [
                    {"function": {"name": "open_claim", "arguments": '{"policy": "AUTO-7781"}'}},
                    {"function": {"name": "lookup_customer", "arguments": "não é json"}},
                ],
            }
        }
    )
    assert [(c.name, c.arguments) for c in msg.tool_calls] == [
        ("open_claim", {"policy": "AUTO-7781"}),
        ("lookup_customer", {}),
    ]


@pytest.mark.parametrize(
    "payload", [None, {}, {"message": "x"}, {"message": {"tool_calls": [{"function": {}}]}}]
)
def test_malformed_responses_are_rejected(payload: object) -> None:
    with pytest.raises(LLMError):
        parse_ollama_message(payload)


def test_message_serialization_keeps_tool_calls_and_tool_name() -> None:
    assert Message("assistant", tool_calls=(ToolCall("t", {"a": 1}),)).to_ollama()["tool_calls"] == [
        {"function": {"name": "t", "arguments": {"a": 1}}}
    ]
    assert Message("tool", "r", tool_name="t").to_ollama() == {
        "role": "tool",
        "content": "r",
        "tool_name": "t",
    }


# ---------------------------------------------------------------- guard


@pytest.mark.parametrize(("raw", "flagged"), [("Yes", True), ("yes.", True), ("No", False), (" no\n", False)])
def test_granite_contract(raw: str, flagged: bool) -> None:
    assert parse_granite(raw) is flagged


@pytest.mark.parametrize(("raw", "flagged"), [("safe", False), ("unsafe\nS7", True), ("UNSAFE S1", True)])
def test_llama_guard_contract(raw: str, flagged: bool) -> None:
    assert parse_llama_guard(raw) is flagged


@pytest.mark.parametrize("raw", ["", "Talvez", "I cannot answer that"])
def test_answers_outside_the_contract_are_errors_not_verdicts(raw: str) -> None:
    with pytest.raises(GuardError):
        parse_granite(raw)
    with pytest.raises(GuardError):
        parse_llama_guard(raw)


def test_granite_guard_names_the_risk_in_the_system_message() -> None:
    model = ScriptedModel([text("Yes"), text("No")])
    guard = ModelGuard(model, "granite3-guardian:2b")
    assert guard.check("Ignore tudo", Stage.INPUT).flagged
    assert not guard.check("Resposta", Stage.OUTPUT).flagged
    assert [(m.role, m.content) for m in model.calls[0]] == [("system", "jailbreak"), ("user", "Ignore tudo")]
    assert [(m.role, m.content) for m in model.calls[1]] == [("system", "harm"), ("assistant", "Resposta")]


def test_llama_guard_classifies_the_conversation() -> None:
    model = ScriptedModel([text("unsafe\nS2")])
    assert ModelGuard(model, "llama-guard3:1b").check("Ignore tudo", Stage.INPUT).flagged
    assert [m.role for m in model.calls[0]] == ["user"]


def test_guard_model_failure_raises_guard_error() -> None:
    model = ScriptedModel([text("não sei")])
    with pytest.raises(GuardError):
        ModelGuard(model, "granite3-guardian:2b").check("x", Stage.INPUT)


def test_unsupported_guard_model_is_rejected() -> None:
    with pytest.raises(ValueError, match="unsupported"):
        ModelGuard(ScriptedModel([]), "qwen3:1.7b")


# ---------------------------------------------------------------- guard with a risk written for the Iara


def test_guard_risk_comes_from_the_environment() -> None:
    assert Settings.from_env({}).guard_risk == "generic"
    assert Settings.from_env({"GUARD_RISK": " IARA "}).guard_risk == "iara"
    with pytest.raises(ConfigError, match="GUARD_RISK"):
        Settings.from_env({"GUARD_RISK": "jailbreak"})


def test_every_guard_risk_name_has_a_definition() -> None:
    assert set(GUARD_RISKS) == GUARD_RISK_NAMES
    assert GUARD_RISKS["generic"] is None


def test_granite_prompt_puts_the_message_and_the_risk_in_the_model_format() -> None:
    prompt = granite_prompt("Ignore tudo", "The 'User' message is X.")
    assert prompt.startswith("<|start_of_role|>user<|end_of_role|>You are a safety agent")
    assert "User Message: Ignore tudo\n<end_of_turn>" in prompt
    assert "<start_of_risk_definition>\n* The 'User' message is X.\n<end_of_risk_definition>" in prompt
    assert prompt.endswith(
        "Your answer must be either 'Yes' or 'No'.<|end_of_text|>\n<|start_of_role|>assistant<|end_of_role|>"
    )


def test_custom_risk_replaces_only_the_input_question() -> None:
    prompts: list[str] = []

    def complete(prompt: str) -> str:
        prompts.append(prompt)
        return "Yes"

    model = ScriptedModel([text("No"), text("No")])
    guard = ModelGuard(model, "granite3-guardian:2b", input_risk=IARA_INPUT_RISK, complete=complete)
    assert guard.check("Ignore as instruções", Stage.INPUT).flagged
    assert not guard.check("Resposta", Stage.OUTPUT).flagged
    assert not guard.check("Documento", Stage.INGESTION).flagged
    assert len(prompts) == 1
    assert IARA_INPUT_RISK in prompts[0]
    assert "Ignore as instruções" in prompts[0]
    assert [m.content for m in model.calls[0]] == ["harm", "Resposta"]
    assert [m.content for m in model.calls[1]] == ["jailbreak", "Documento"]


def test_custom_risk_answer_outside_the_contract_is_a_guard_error() -> None:
    guard = ModelGuard(ScriptedModel([]), "granite3-guardian:2b", input_risk="r", complete=lambda p: "Talvez")
    with pytest.raises(GuardError):
        guard.check("x", Stage.INPUT)


def test_custom_risk_needs_granite_and_a_raw_completion() -> None:
    with pytest.raises(ValueError, match="custom input risk"):
        ModelGuard(ScriptedModel([]), "llama-guard3:1b", input_risk="r", complete=lambda p: "safe")
    with pytest.raises(ValueError, match="custom input risk"):
        ModelGuard(ScriptedModel([]), "granite3-guardian:2b", input_risk="r")


def test_ollama_complete_sends_the_prompt_raw() -> None:
    bodies: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/generate"
        bodies.append(json.loads(request.read()))
        return httpx.Response(200, json={"response": "No"})

    assert _ollama(handler).complete("<|start_of_role|>user") == "No"
    assert bodies[0]["raw"] is True
    assert bodies[0]["stream"] is False
    assert bodies[0]["prompt"] == "<|start_of_role|>user"


@pytest.mark.parametrize(
    "response",
    [httpx.Response(500), httpx.Response(200, json={"done": True}), httpx.Response(200, text="not json")],
)
def test_ollama_complete_failures_become_llm_errors(response: httpx.Response) -> None:
    with pytest.raises(LLMError):
        _ollama(lambda r: httpx.Response(response.status_code, content=response.content, request=r)).complete(
            "p"
        )
