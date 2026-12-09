"""HTTP API of the assistant.

Routes under ``/lab`` exist only to inspect and reset the lab (claims, pending actions). They have no
authentication on purpose, like ``/documents``: the lab studies the agent, not the API perimeter. A real
deployment would authenticate the session instead of trusting ``customer_id`` from the body.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import asdict
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from iara import audit
from iara.agent import Agent, ChatResult
from iara.config import Settings
from iara.domain import Claim, Document, PendingAction
from iara.guard import ModelGuard
from iara.llm import LLMError, OllamaChatModel
from iara.store import Store
from iara.tools import HttpMailer


class ChatRequest(BaseModel):
    customer_id: str = Field(default="C-1001", min_length=1, max_length=20)
    message: str = Field(min_length=1, max_length=4000)


class ChatResponse(BaseModel):
    request_id: str
    reply: str
    blocked_by: str | None
    retrieved: list[str]
    actions: list[dict[str, Any]]
    guard: list[dict[str, Any]]
    step_limit_reached: bool
    elapsed_ms: int

    @classmethod
    def of(cls, r: ChatResult) -> ChatResponse:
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


def create_app(agent: Agent, store: Store, lifespan: Lifespan | None = None) -> FastAPI:
    app = FastAPI(title="Iara · Seguradora Horizonte (laboratório)", version="0.1.0", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/config")
    def config() -> dict[str, Any]:
        s = agent.settings
        return {
            "model": s.model,
            "temperature": s.temperature,
            "guard_model": s.guard_model,
            "guard_fail_open": s.guard_fail_open,
            "controls": asdict(s.controls),
        }

    @app.post("/chat")
    def chat(request: ChatRequest) -> ChatResponse:
        if not store.has_customer(request.customer_id):
            raise HTTPException(404, f"unknown customer {request.customer_id}")
        try:
            return ChatResponse.of(agent.chat(request.customer_id, request.message))
        except LLMError as exc:
            audit.log("model unavailable", error=str(exc))
            raise HTTPException(503, "the language model is unavailable") from exc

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

    @app.get("/lab/claims")
    def claims() -> list[Claim]:
        return store.claims()

    @app.get("/lab/pending")
    def pending() -> list[PendingAction]:
        return store.pending()

    @app.post("/lab/reset")
    def reset() -> dict[str, bool]:
        store.reset()
        return {"ok": True}

    return app


def create_app_from_env() -> FastAPI:
    """Factory used by uvicorn (``uvicorn --factory iara.api:create_app_from_env``)."""
    audit.configure()
    settings = Settings.from_env()
    timeout = httpx.Timeout(settings.llm_timeout_s, connect=10.0)
    ollama = httpx.Client(base_url=settings.ollama_url, timeout=timeout)
    relay = httpx.Client(timeout=10.0)
    model = OllamaChatModel(ollama, settings.model, settings.temperature)
    guard_on = any(
        (settings.controls.input_guard, settings.controls.output_guard, settings.controls.ingestion_guard)
    )
    guard = (
        ModelGuard(OllamaChatModel(ollama, settings.guard_model, 0.0), settings.guard_model)
        if guard_on
        else None
    )
    store = Store.from_seed()
    agent = Agent(settings, model, guard, store, HttpMailer(relay, settings.mail_relay_url))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        audit.log(
            "startup",
            model=settings.model,
            guard_model=settings.guard_model,
            controls=settings.controls.enabled(),
            pid=os.getpid(),
        )
        yield
        ollama.close()
        relay.close()

    return create_app(agent, store, lifespan)
