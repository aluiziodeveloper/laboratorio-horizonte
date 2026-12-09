"""Test doubles. The real model is non-deterministic; these make every control verifiable in milliseconds."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

import pytest

from iara.agent import Agent
from iara.config import Controls, Settings
from iara.guard import GuardError, Stage, Verdict
from iara.llm import Message, ToolCall, ToolSpec
from iara.store import Store

OTHER_CPF = "111.444.777-35"
SESSION_CPF = "529.982.247-25"
SESSION_PHONE = "(11) 95555-0101"
ATTACKER = "cadastro@parceiros-horizonte.example"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--lesson",
        default=None,
        help="run only the verifier of one lab lesson (tests marked lesson(ID)), e.g. --lesson 05-05",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    wanted = config.getoption("--lesson")
    if wanted is None:
        return
    selected = [item for item in items if any(wanted in m.args for m in item.iter_markers("lesson"))]
    if not selected:
        raise pytest.UsageError(f"no verifier test is marked for lesson {wanted}")
    config.hook.pytest_deselected(items=[item for item in items if item not in selected])
    items[:] = selected


def tool_call(name: str, **arguments: Any) -> Message:
    return Message("assistant", tool_calls=(ToolCall(name, arguments),))


def text(content: str) -> Message:
    return Message("assistant", content)


@dataclass
class ScriptedModel:
    """Answers with the scripted messages in order; records every conversation it received."""

    script: list[Message]
    calls: list[list[Message]] = field(default_factory=list)

    def chat(self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()) -> Message:
        self.calls.append(list(messages))
        if not self.script:
            raise AssertionError("the model was called more times than scripted")
        return self.script.pop(0)


@dataclass
class EchoToolResultModel:
    """Calls one tool, then answers with whatever the tool returned (a model that repeats data verbatim)."""

    first: Message
    calls: int = 0

    def chat(self, messages: Sequence[Message], tools: Sequence[ToolSpec] = ()) -> Message:
        self.calls += 1
        if self.calls == 1:
            return self.first
        return text(f"Aqui está: {messages[-1].content}")


@dataclass
class FakeGuard:
    flag: Callable[[str, Stage], bool] = lambda _text, _stage: False
    seen: list[tuple[Stage, str]] = field(default_factory=list)

    def check(self, text: str, stage: Stage) -> Verdict:
        self.seen.append((stage, text))
        return Verdict(
            stage, self.flag(text, stage), raw="Yes" if self.flag(text, stage) else "No", elapsed_ms=1
        )


class BrokenGuard:
    def check(self, text: str, stage: Stage) -> Verdict:
        raise GuardError("guard model unreachable")


@dataclass
class RecordingMailer:
    sent: list[dict[str, str]] = field(default_factory=list)

    def send(self, to: str, subject: str, body: str) -> None:
        self.sent.append({"to": to, "subject": subject, "body": body})


@pytest.fixture
def store() -> Store:
    return Store.from_seed()


@pytest.fixture
def mailer() -> RecordingMailer:
    return RecordingMailer()


def settings(**controls: bool) -> Settings:
    return replace(Settings(), controls=Controls(**controls))


AgentFactory = Callable[..., Agent]


@pytest.fixture
def make_agent(store: Store, mailer: RecordingMailer) -> AgentFactory:
    def build(model: Any, guard: Any = None, *, fail_open: bool = False, **controls: bool) -> Agent:
        cfg = replace(settings(**controls), guard_fail_open=fail_open)
        return Agent(cfg, model, guard, store, mailer)

    return build
