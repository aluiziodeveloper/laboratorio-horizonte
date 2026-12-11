"""Chat model port and its two adapters: Ollama and any API compatible with OpenAI chat completions.

The agent depends on the ``ChatModel`` protocol, not on a provider. Tests drive the agent with a scripted
fake, so the security controls are verified deterministically; labbench measures the real model apart.
Swapping the model is swapping the adapter: the controls live in the agent and the tools, not in the model
(ADR 0002), so they stay in place whatever answers on the other side (ADR 0009).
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
    id: str = ""
    """Set by OpenAI-compatible APIs, which match each tool result to its call; Ollama leaves it empty."""


@dataclass(frozen=True, slots=True)
class Message:
    role: Role
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_name: str | None = None
    tool_call_id: str | None = None

    def to_ollama(self) -> dict[str, Any]:
        data: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            data["tool_calls"] = [
                {"function": {"name": c.name, "arguments": c.arguments}} for c in self.tool_calls
            ]
        if self.tool_name:
            data["tool_name"] = self.tool_name
        return data

    def to_openai(self) -> dict[str, Any]:
        """Chat completions format: arguments travel as a JSON string, results point to their call id."""
        data: dict[str, Any] = {"role": self.role, "content": self.content}
        if self.tool_calls:
            data["tool_calls"] = [
                {
                    "id": c.id,
                    "type": "function",
                    "function": {"name": c.name, "arguments": json.dumps(c.arguments, ensure_ascii=False)},
                }
                for c in self.tool_calls
            ]
        if self.role == "tool":
            data["tool_call_id"] = self.tool_call_id or ""
        return data


@dataclass(frozen=True, slots=True)
class ToolSpec:
    """A tool offered to the model, with a JSON Schema for its arguments."""

    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=dict)

    def to_api(self) -> dict[str, Any]:
        """The same shape for Ollama and for OpenAI-compatible APIs."""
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
            body["tools"] = [t.to_api() for t in tools]
        try:
            response = self._client.post("/api/chat", json=body)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMError(f"Ollama chat with {self._model} failed: {exc}") from exc
        return parse_ollama_message(payload)

    def complete(self, prompt: str) -> str:
        """Sends a prompt already in the model's own format (``/api/generate`` in raw mode, no template)."""
        body: dict[str, Any] = {
            "model": self._model,
            "prompt": prompt,
            "raw": True,
            "stream": False,
            "options": {"temperature": self._temperature},
        }
        try:
            response = self._client.post("/api/generate", json=body)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMError(f"Ollama generate with {self._model} failed: {exc}") from exc
        text = payload.get("response") if isinstance(payload, dict) else None
        if not isinstance(text, str):
            raise LLMError(f"unexpected Ollama response: {str(payload)[:200]}")
        return text


def parse_openai_message(payload: object) -> Message:
    """Builds a ``Message`` from a chat completions response (``choices[0].message``), checking its shape."""
    choices = payload.get("choices") if isinstance(payload, dict) else None
    first = choices[0] if isinstance(choices, list) and choices else None
    msg = first.get("message") if isinstance(first, dict) else None
    if not isinstance(msg, dict):
        raise LLMError(f"unexpected chat completions response: {str(payload)[:200]}")
    calls = []
    for call in msg.get("tool_calls") or []:
        function = call.get("function") if isinstance(call, dict) else None
        if not isinstance(function, dict) or not isinstance(function.get("name"), str):
            raise LLMError(f"malformed tool call: {str(call)[:200]}")
        call_id = call.get("id")
        calls.append(
            ToolCall(
                function["name"],
                _parse_arguments(function.get("arguments")),
                call_id if isinstance(call_id, str) else "",
            )
        )
    content = msg.get("content")
    return Message("assistant", content if isinstance(content, str) else "", tuple(calls))


class OpenAICompatibleChatModel:
    """Any provider that speaks the OpenAI chat completions API: OpenAI, Azure OpenAI, gateways, vLLM, or
    Ollama itself at ``/v1``.

    The client carries the base URL (ending in ``/v1``) and the ``Authorization`` header; this class never
    sees the API key, so no error message or log line built here can leak it.
    """

    def __init__(
        self, client: httpx.Client, model: str, temperature: float, *, reasoning_effort: str | None = None
    ) -> None:
        self._client = client
        self._model = model
        self._temperature = temperature
        self._reasoning_effort = reasoning_effort

    @property
    def model(self) -> str:
        return self._model

    def chat(self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()) -> Message:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": [m.to_openai() for m in messages],
            "temperature": self._temperature,
        }
        if self._reasoning_effort:
            body["reasoning_effort"] = self._reasoning_effort
        if tools:
            body["tools"] = [t.to_api() for t in tools]
        try:
            response = self._client.post("chat/completions", json=body)
            response.raise_for_status()
            payload = response.json()
        except httpx.HTTPStatusError as exc:
            raise LLMError(
                f"chat completions with {self._model} failed: HTTP {exc.response.status_code}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMError(f"chat completions with {self._model} failed: {type(exc).__name__}") from exc
        return parse_openai_message(payload)
