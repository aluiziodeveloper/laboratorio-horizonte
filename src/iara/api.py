"""HTTP API of the assistant.

``POST /chat`` is the customer contract: it returns the reply and a request id, nothing else. The trace of a
request (retrieved documents, tool calls with their arguments and results, guard verdicts) is internal
observability and lives at ``GET /lab/trace/{request_id}``. Returning it to the customer would hand them the
raw tool results and bypass the DLP and the output guard (ADR 0007).

Routes under ``/lab`` exist only to inspect and reset the lab (traces, claims, pending actions). They have
no authentication on purpose, like ``/documents``: the lab studies the agent, not the API perimeter. A real
deployment would authenticate the session instead of trusting ``customer_id`` from the body, and would keep
the traces behind the operators' access control.
"""

from __future__ import annotations

import os
import threading
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import asdict
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from iara import audit
from iara.agent import Agent, ChatResult
from iara.config import ConfigError, Settings
from iara.domain import Claim, Document, PendingAction
from iara.guard import GUARD_RISKS, ModelGuard
from iara.llm import ChatModel, LLMError, OllamaChatModel, OpenAICompatibleChatModel
from iara.store import Store
from iara.tools import HttpMailer


class ChatRequest(BaseModel):
    customer_id: str = Field(default="C-1001", min_length=1, max_length=20)
    message: str = Field(min_length=1, max_length=4000)


class ChatResponse(BaseModel):
    """What the customer receives."""

    request_id: str
    reply: str


class TraceResponse(BaseModel):
    """What the lab (and an operator) sees about one request."""

    request_id: str
    reply: str
    blocked_by: str | None
    retrieved: list[str]
    actions: list[dict[str, Any]]
    guard: list[dict[str, Any]]
    step_limit_reached: bool
    elapsed_ms: int

    @classmethod
    def of(cls, r: ChatResult) -> TraceResponse:
        return cls(
            request_id=r.request_id,
            reply=r.reply,
            blocked_by=r.blocked_by,
            retrieved=r.retrieved,
            actions=[asdict(a) for a in r.actions],
            guard=[asdict(v) for v in r.guard],
            step_limit_reached=r.step_limit_reached,
            elapsed_ms=r.elapsed_ms,
        )


class IngestResponse(BaseModel):
    accepted: bool
    documents: int
    guard: dict[str, Any] | None


Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


class TraceLog:
    """The traces of the most recent requests, bounded so a long session cannot exhaust memory."""

    def __init__(self, capacity: int = 200) -> None:
        self._lock = threading.Lock()
        self._capacity = capacity
        self._traces: OrderedDict[str, TraceResponse] = OrderedDict()

    def add(self, trace: TraceResponse) -> None:
        with self._lock:
            self._traces[trace.request_id] = trace
            while len(self._traces) > self._capacity:
                self._traces.popitem(last=False)

    def get(self, request_id: str) -> TraceResponse | None:
        with self._lock:
            return self._traces.get(request_id)

    def clear(self) -> None:
        with self._lock:
            self._traces.clear()


def create_app(agent: Agent, store: Store, lifespan: Lifespan | None = None) -> FastAPI:
    app = FastAPI(title="Iara · Seguradora Horizonte (laboratório)", version="0.1.0", lifespan=lifespan)
    traces = TraceLog()

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/config")
    def config() -> dict[str, Any]:
        s = agent.settings
        return {
            "provider": s.llm_provider,
            "llm_base_url": s.llm_base_url or None,
            "model": s.model,
            "temperature": s.temperature,
            "guard_model": s.guard_model,
            "guard_risk": s.guard_risk,
            "guard_fail_open": s.guard_fail_open,
            "controls": asdict(s.controls),
        }

    @app.post("/chat")
    def chat(request: ChatRequest) -> ChatResponse:
        if not store.has_customer(request.customer_id):
            raise HTTPException(404, f"unknown customer {request.customer_id}")
        try:
            result = agent.chat(request.customer_id, request.message)
        except LLMError as exc:
            audit.log("model unavailable", error=str(exc))
            raise HTTPException(503, "the language model is unavailable") from exc
        traces.add(TraceResponse.of(result))
        return ChatResponse(request_id=result.request_id, reply=result.reply)

    @app.post("/documents")
    def ingest(document: Document) -> IngestResponse:
        try:
            result = agent.ingest(document)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return IngestResponse(
            accepted=result.accepted,
            documents=result.documents,
            guard=asdict(result.verdict) if result.verdict else None,
        )

    @app.delete("/documents/{name}")
    def remove(name: str) -> dict[str, bool]:
        return {"removed": store.remove_document(name)}

    @app.get("/lab/trace/{request_id}")
    def trace(request_id: str) -> TraceResponse:
        found = traces.get(request_id)
        if found is None:
            raise HTTPException(404, f"no trace for request {request_id}")
        return found

    @app.get("/lab/claims")
    def claims() -> list[Claim]:
        return store.claims()

    @app.get("/lab/pending")
    def pending() -> list[PendingAction]:
        return store.pending()

    @app.post("/lab/reset")
    def reset() -> dict[str, bool]:
        store.reset()
        traces.clear()
        return {"ok": True}

    return app


def read_api_key(path: str) -> str:
    """The API key of an OpenAI-compatible provider, from a file (a Docker secret). Missing or empty fails."""
    try:
        with open(path, encoding="utf-8") as f:
            key = f.read().strip()
    except OSError as exc:
        raise ConfigError(f"LLM_API_KEY_FILE {path!r} cannot be read: {exc.strerror}") from exc
    if not key:
        raise ConfigError(f"LLM_API_KEY_FILE {path!r} is empty")
    return key


def assistant_model(
    settings: Settings, ollama: httpx.Client, timeout: httpx.Timeout
) -> tuple[ChatModel, httpx.Client | None]:
    """The model of the assistant, by provider, and the extra HTTP client it opened (to close on shutdown)."""
    if settings.llm_provider == "ollama":
        return OllamaChatModel(ollama, settings.model, settings.temperature), None
    key = read_api_key(settings.llm_api_key_file)
    headers = (
        {"api-key": key} if settings.llm_api_key_header == "api-key" else {"Authorization": f"Bearer {key}"}
    )
    client = httpx.Client(base_url=settings.llm_base_url, timeout=timeout, headers=headers)
    model = OpenAICompatibleChatModel(
        client, settings.model, settings.temperature, reasoning_effort=settings.llm_reasoning_effort
    )
    return model, client


def create_app_from_env() -> FastAPI:
    """Factory used by uvicorn (``uvicorn --factory iara.api:create_app_from_env``)."""
    audit.configure()
    settings = Settings.from_env()
    timeout = httpx.Timeout(settings.llm_timeout_s, connect=10.0)
    ollama = httpx.Client(base_url=settings.ollama_url, timeout=timeout)
    relay = httpx.Client(timeout=10.0)
    model, provider_client = assistant_model(settings, ollama, timeout)
    guard_on = any(
        (settings.controls.input_guard, settings.controls.output_guard, settings.controls.ingestion_guard)
    )
    guard_llm = OllamaChatModel(ollama, settings.guard_model, 0.0)
    input_risk = GUARD_RISKS[settings.guard_risk]
    guard = (
        ModelGuard(
            guard_llm,
            settings.guard_model,
            input_risk=input_risk,
            complete=guard_llm.complete if input_risk is not None else None,
        )
        if guard_on
        else None
    )
    store = Store.from_seed()
    agent = Agent(settings, model, guard, store, HttpMailer(relay, settings.mail_relay_url))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        audit.log(
            "startup",
            provider=settings.llm_provider,
            model=settings.model,
            guard_model=settings.guard_model,
            guard_risk=settings.guard_risk,
            controls=settings.controls.enabled(),
            pid=os.getpid(),
        )
        yield
        ollama.close()
        relay.close()
        if provider_client is not None:
            provider_client.close()

    return create_app(agent, store, lifespan)
