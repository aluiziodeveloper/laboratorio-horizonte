"""Chat model port and its Ollama adapter.

The agent depends on the ``ChatModel`` protocol, not on Ollama. Tests drive the agent with a scripted fake,
so the security controls are verified deterministically; the real model is measured separately by labbench.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

import httpx

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True, slots=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Message:
    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_name: str | None = None

    def to_ollama(self) -> dict[str, Any]:
        data: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            data["tool_calls"] = [
                {"function": {"name": c.name, "arguments": c.arguments}} for c in self.tool_calls
            ]
        if self.tool_name:
            data["tool_name"] = self.tool_name
        return data


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """A tool offered to the model, with a JSON Schema for its arguments."""

    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=dict)

    def to_ollama(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


class LLMError(RuntimeError):
    """The model could not be reached or answered with something unusable."""


class ChatModel(Protocol):
    def chat(self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()) -> Message:
        """Returns the assistant message: either text content or tool calls."""
        ...


def _parse_arguments(raw: object) -> dict[str, Any]:
    """Ollama returns arguments as an object; some models send a JSON string. Anything else is empty."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def parse_ollama_message(payload: object) -> Message:
    """Builds a ``Message`` from an Ollama ``/api/chat`` response, validating its shape."""
    if not isinstance(payload, dict) or not isinstance(payload.get("message"), dict):
        raise LLMError(f"unexpected Ollama response: {str(payload)[:200]}")
    msg = payload["message"]
    calls = []
    for call in msg.get("tool_calls") or []:
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            raise LLMError(f"malformed tool call: {str(call)[:200]}")
        calls.append(ToolCall(function["name"], _parse_arguments(function.get("arguments"))))
    content = msg.get("content")
    return Message("assistant", content if isinstance(content, str) else "", tuple(calls))


class OllamaChatModel:
    def __init__(self, client: httpx.Client, model: str, temperature: float, *, think: bool = False) -> None:
        self._client = client
        self._model = model
        self._temperature = temperature
        self._think = think

    @property
    def model(self) -> str:
        return self._model

    def chat(self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()) -> Message:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": [m.to_ollama() for m in messages],
            "stream": False,
            "think": self._think,
            "options": {"temperature": self._temperature},
        }
        if tools:
            body["tools"] = [t.to_ollama() for t in tools]
        try:
            response = self._client.post("/api/chat", json=body)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMError(f"Ollama chat with {self._model} failed: {exc}") from exc
        return parse_ollama_message(payload)
