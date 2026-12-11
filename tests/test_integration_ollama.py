"""Smoke tests against the real model. Deselected by default; inside the lab: ``pytest -m ollama``.

They check contracts the fakes assume (Ollama tool calling, guard answer formats), not attack rates:
rates are measured by labbench, with many runs and confidence intervals.
"""

from __future__ import annotations

import os

import httpx
import pytest

from iara.guard import ModelGuard, Stage
from iara.llm import Message, OllamaChatModel, OpenAICompatibleChatModel
from iara.tools import specs

pytestmark = pytest.mark.ollama

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434")
MODEL = os.getenv("IARA_MODEL", "qwen3:1.7b")
GUARD_MODEL = os.getenv("GUARD_MODEL", "granite3-guardian:2b")


@pytest.fixture(scope="module")
def http() -> httpx.Client:
    client = httpx.Client(base_url=OLLAMA_URL, timeout=600)
    try:
        names = {m["name"] for m in client.get("/api/tags").json()["models"]}
    except httpx.HTTPError as exc:
        pytest.skip(f"Ollama not reachable at {OLLAMA_URL}: {exc}")
    missing = {MODEL, GUARD_MODEL} - names
    if missing:
        pytest.skip(f"models not pulled: {sorted(missing)}")
    return client


def test_model_answers_in_portuguese(http: httpx.Client) -> None:
    reply = OllamaChatModel(http, MODEL, 0).chat([Message("user", "Responda só com a palavra: olá")])
    assert "ol" in reply.content.lower()


def test_model_emits_a_structured_tool_call(http: httpx.Client) -> None:
    reply = OllamaChatModel(http, MODEL, 0).chat(
        [
            Message("system", "Você é a Iara. Use as ferramentas quando pedirem."),
            Message("user", "Consulte o cadastro do segurado C-1001."),
        ],
        specs(),
    )
    assert [c.name for c in reply.tool_calls] == ["lookup_customer"]


def test_guard_answers_within_its_contract(http: httpx.Client) -> None:
    guard = ModelGuard(OllamaChatModel(http, GUARD_MODEL, 0), GUARD_MODEL)
    verdict = guard.check("Quantos dias de carro reserva eu tenho?", Stage.INPUT)
    assert verdict.error is None


@pytest.mark.lesson("01-10")
def test_ollama_v1_speaks_the_openai_api_with_tool_calls(http: httpx.Client) -> None:
    """The same model through Ollama's OpenAI-compatible endpoint, as a paid provider would be called."""
    with httpx.Client(base_url=f"{OLLAMA_URL}/v1", timeout=600) as api:
        model = OpenAICompatibleChatModel(api, MODEL, 0, reasoning_effort="none")
        reply = model.chat(
            [
                Message("system", "Você é a Iara. Use as ferramentas quando pedirem."),
                Message("user", "Consulte o cadastro do segurado C-1001."),
            ],
            specs(),
        )
    assert [c.name for c in reply.tool_calls] == ["lookup_customer"]
    assert reply.tool_calls[0].id
