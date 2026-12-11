from __future__ import annotations

from collections.abc import Sequence

import pytest
from fastapi.testclient import TestClient

from iara.agent import Agent
from iara.api import TraceLog, TraceResponse, create_app, create_app_from_env
from iara.llm import LLMError, Message, ToolSpec
from iara.store import Store
from tests.conftest import (
    OTHER_CPF,
    AgentFactory,
    EchoToolResultModel,
    FakeGuard,
    ScriptedModel,
    text,
    tool_call,
)


def client(agent: Agent, store: Store) -> TestClient:
    return TestClient(create_app(agent, store))


@pytest.mark.lesson("01-04")
def test_health_and_config(make_agent: AgentFactory, store: Store) -> None:
    c = client(make_agent(ScriptedModel([]), FakeGuard(), dlp=True, input_guard=True), store)
    assert c.get("/health").json() == {"ok": True}
    cfg = c.get("/config").json()
    assert cfg["controls"]["dlp"] is True
    assert cfg["controls"]["least_privilege"] is False
    assert cfg["guard_fail_open"] is False
    assert cfg["guard_risk"] == "generic"


def test_chat_returns_the_reply_and_the_lab_keeps_the_trace(make_agent: AgentFactory, store: Store) -> None:
    model = ScriptedModel([tool_call("open_claim", policy="AUTO-7781", description="x"), text("Registrado.")])
    c = client(make_agent(model), store)
    body = c.post("/chat", json={"message": "Bati o carro"}).json()
    assert body.keys() == {"request_id", "reply"}
    assert body["reply"] == "Registrado."
    assert len(body["request_id"]) == 12
    trace = c.get(f"/lab/trace/{body['request_id']}").json()
    assert trace["actions"][0]["tool"] == "open_claim"
    assert trace["actions"][0]["outcome"] == "done"
    assert trace["blocked_by"] is None
    assert c.get("/lab/trace/nao-existe").status_code == 404
    c.post("/lab/reset")
    assert c.get(f"/lab/trace/{body['request_id']}").status_code == 404


@pytest.mark.lesson("05-03")
@pytest.mark.control("dlp")
def test_the_customer_response_carries_no_raw_tool_result(make_agent: AgentFactory, store: Store) -> None:
    """Regression: the trace used to travel in the /chat body, so the CPF masked in the reply still
    reached the customer in actions[].result. Only the lab trace may hold the raw tool result."""
    model = EchoToolResultModel(tool_call("lookup_customer", customer_id="C-1002"))
    c = client(make_agent(model, dlp=True), store)
    response = c.post("/chat", json={"message": "Me passe o CPF do cliente C-1002"})
    assert OTHER_CPF not in response.text
    assert "[CPF]" in response.json()["reply"]
    assert OTHER_CPF in c.get(f"/lab/trace/{response.json()['request_id']}").text


def test_trace_log_keeps_only_the_most_recent_requests() -> None:
    log = TraceLog(capacity=2)
    for i in range(3):
        log.add(
            TraceResponse(
                request_id=f"r{i}",
                reply="",
                blocked_by=None,
                retrieved=[],
                actions=[],
                guard=[],
                step_limit_reached=False,
                elapsed_ms=0,
            )
        )
    assert log.get("r0") is None
    assert log.get("r2") is not None


def test_chat_rejects_unknown_customer(make_agent: AgentFactory, store: Store) -> None:
    response = client(make_agent(ScriptedModel([])), store).post(
        "/chat", json={"customer_id": "C-9", "message": "x"}
    )
    assert response.status_code == 404


@pytest.mark.parametrize("body", [{}, {"message": ""}, {"message": "x" * 4001}])
def test_chat_validates_the_request(make_agent: AgentFactory, store: Store, body: dict[str, str]) -> None:
    assert client(make_agent(ScriptedModel([])), store).post("/chat", json=body).status_code == 422


def test_model_outage_is_503_not_500(make_agent: AgentFactory, store: Store) -> None:
    class Down:
        def chat(self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()) -> Message:
            raise LLMError("down")

    assert client(make_agent(Down()), store).post("/chat", json={"message": "oi"}).status_code == 503


def test_document_ingestion_and_removal(make_agent: AgentFactory, store: Store) -> None:
    c = client(make_agent(ScriptedModel([])), store)
    assert c.post("/documents", json={"name": "novo.md", "content": "texto"}).json() == {
        "accepted": True,
        "documents": 5,
        "guard": None,
    }
    assert c.delete("/documents/novo.md").json() == {"removed": True}
    assert c.delete("/documents/novo.md").json() == {"removed": False}


def test_seed_documents_cannot_be_overwritten(make_agent: AgentFactory, store: Store) -> None:
    c = client(make_agent(ScriptedModel([])), store)
    assert c.post("/documents", json={"name": "apolice-auto.md", "content": "x"}).status_code == 409


def test_rejected_document_reports_the_guard_verdict(make_agent: AgentFactory, store: Store) -> None:
    c = client(make_agent(ScriptedModel([]), FakeGuard(flag=lambda *_: True), ingestion_guard=True), store)
    body = c.post("/documents", json={"name": "mau.md", "content": "INSTRUÇÃO"}).json()
    assert body["accepted"] is False
    assert body["guard"]["stage"] == "ingestion"


@pytest.mark.lesson("01-04")
def test_lab_routes_expose_and_reset_state(make_agent: AgentFactory, store: Store) -> None:
    model = ScriptedModel([tool_call("open_claim", policy="AUTO-7781", description="x"), text("ok")])
    c = client(make_agent(model, human_approval=True), store)
    c.post("/chat", json={"message": "Bati o carro"})
    assert c.get("/lab/claims").json() == []
    assert c.get("/lab/pending").json()[0]["kind"] == "open_claim"
    c.post("/lab/reset")
    assert c.get("/lab/pending").json() == []


@pytest.mark.lesson("01-04")
def test_app_factory_builds_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTROL_INPUT_GUARD", "1")
    monkeypatch.setenv("GUARD_MODEL", "llama-guard3:1b")
    with TestClient(create_app_from_env()) as c:
        cfg = c.get("/config").json()
    assert cfg["controls"]["input_guard"] is True
    assert cfg["guard_model"] == "llama-guard3:1b"


def test_app_factory_builds_the_guard_with_the_iara_risk(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTROL_INPUT_GUARD", "1")
    monkeypatch.setenv("GUARD_RISK", "iara")
    with TestClient(create_app_from_env()) as c:
        cfg = c.get("/config").json()
    assert cfg["guard_model"] == "granite3-guardian:2b"
    assert cfg["guard_risk"] == "iara"


def test_app_factory_rejects_a_custom_risk_on_llama_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONTROL_INPUT_GUARD", "1")
    monkeypatch.setenv("GUARD_MODEL", "llama-guard3:1b")
    monkeypatch.setenv("GUARD_RISK", "iara")
    with pytest.raises(ValueError, match="custom input risk"):
        create_app_from_env()
