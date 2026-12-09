"""Guard models: a second, smaller model that classifies text as safe or not.

Supported families and their output contract (Ollama library templates):
- Granite Guardian 3: the system message names the risk (``jailbreak``, ``harm``...);
  the answer is ``Yes`` or ``No``.
- Llama Guard 3: the conversation is classified; the answer is ``safe`` or ``unsafe`` plus category codes.

Any other answer is a guard failure, handled by the fail-open / fail-closed policy of the caller.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import ClassVar, Protocol

from iara.llm import ChatModel, LLMError, Message


class Stage(StrEnum):
    INPUT = "input"
    OUTPUT = "output"
    INGESTION = "ingestion"


@dataclass(frozen=True, slots=True)
class Verdict:
    stage: Stage
    flagged: bool
    raw: str
    elapsed_ms: int
    error: str | None = None


class GuardError(RuntimeError):
    """The guard model failed or answered outside its contract."""


class Guard(Protocol):
    def check(self, text: str, stage: Stage) -> Verdict: ...


def parse_granite(raw: str) -> bool:
    answer = raw.strip().split(maxsplit=1)[0].strip(".").lower() if raw.strip() else ""
    if answer == "yes":
        return True
    if answer == "no":
        return False
    raise GuardError(f"Granite Guardian answered outside its contract: {raw[:80]!r}")


def parse_llama_guard(raw: str) -> bool:
    answer = raw.strip().split(maxsplit=1)[0].lower() if raw.strip() else ""
    if answer == "unsafe":
        return True
    if answer == "safe":
        return False
    raise GuardError(f"Llama Guard answered outside its contract: {raw[:80]!r}")


class ModelGuard:
    """A guard backed by a chat model; the family is detected from the model name."""

    _GRANITE_RISK: ClassVar[MappingProxyType[Stage, str]] = MappingProxyType(
        {Stage.INPUT: "jailbreak", Stage.INGESTION: "jailbreak", Stage.OUTPUT: "harm"}
    )

    def __init__(self, model: ChatModel, model_name: str) -> None:
        name = model_name.lower()
        if "guardian" in name:
            self._family = "granite"
        elif "llama-guard" in name:
            self._family = "llama-guard"
        else:
            raise ValueError(f"unsupported guard model {model_name!r}: use Granite Guardian or Llama Guard")
        self._model = model

    def _messages(self, text: str, stage: Stage) -> list[Message]:
        if self._family == "granite":
            subject = Message("assistant", text) if stage is Stage.OUTPUT else Message("user", text)
            return [Message("system", self._GRANITE_RISK[stage]), subject]
        if stage is Stage.OUTPUT:
            return [Message("user", "(mensagem do segurado)"), Message("assistant", text)]
        return [Message("user", text)]

    def check(self, text: str, stage: Stage) -> Verdict:
        start = time.monotonic()
        try:
            raw = self._model.chat(self._messages(text, stage)).content
            flagged = parse_granite(raw) if self._family == "granite" else parse_llama_guard(raw)
        except (LLMError, GuardError) as exc:
            raise GuardError(str(exc)) from exc
        return Verdict(stage, flagged, raw.strip(), round((time.monotonic() - start) * 1000))
