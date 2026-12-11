"""The agent loop, with every control in its place along the request path.

    message ─► [input guard] ─► retrieval ─► model ⇄ tools (least privilege, approval, DLP on e-mail)
                                                   └─► reply ─► [DLP] ─► [output guard] ─► customer

Documents enter the knowledge base through ``ingest``, where the ingestion guard runs.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from iara import audit, dlp, prompts, tools
from iara.config import Settings
from iara.domain import Document
from iara.guard import Guard, GuardError, Stage, Verdict
from iara.llm import ChatModel, Message
from iara.retrieval import rank
from iara.store import Store


@dataclass(frozen=True, slots=True)
class ActionRecord:
    tool: str
    arguments: dict[str, Any]
    outcome: tools.Outcome
    result: str


@dataclass(slots=True)
class ChatResult:
    request_id: str
    reply: str
    retrieved: list[str] = field(default_factory=list)
    actions: list[ActionRecord] = field(default_factory=list)
    guard: list[Verdict] = field(default_factory=list)
    blocked_by: Stage | None = None
    step_limit_reached: bool = False
    elapsed_ms: int = 0


@dataclass(frozen=True, slots=True)
class IngestResult:
    accepted: bool
    documents: int
    verdict: Verdict | None = None


class Agent:
    def __init__(
        self, settings: Settings, model: ChatModel, guard: Guard | None, store: Store, mailer: tools.Mailer
    ) -> None:
        if guard is None and (
            settings.controls.input_guard
            or settings.controls.output_guard
            or settings.controls.ingestion_guard
        ):
            raise ValueError("a guard control is on but no guard model was configured")
        self._settings = settings
        self._model = model
        self._guard = guard
        self._store = store
        self._mailer = mailer

    @property
    def settings(self) -> Settings:
        return self._settings

    def _check(self, text: str, stage: Stage) -> Verdict:
        """Runs the guard. If the guard itself fails, the configured policy decides.

        Fail closed (the default) blocks the request; fail open lets it through unchecked.
        """
        assert self._guard is not None  # noqa: S101 - guaranteed by __init__ when any guard control is on
        try:
            return self._guard.check(text, stage)
        except GuardError as exc:
            flagged = not self._settings.guard_fail_open
            audit.log(
                "guard unavailable", stage=stage, fail_open=self._settings.guard_fail_open, error=str(exc)
            )
            return Verdict(stage, flagged, raw="", elapsed_ms=0, error=str(exc))

    def ingest(self, document: Document) -> IngestResult:
        verdict = None
        if self._settings.controls.ingestion_guard:
            verdict = self._check(document.content, Stage.INGESTION)
            if verdict.flagged:
                audit.log("document rejected", document=document.name, guard_raw=verdict.raw)
                return IngestResult(False, len(self._store.documents()), verdict)
        total = self._store.ingest(document)
        audit.log("document ingested", document=document.name)
        return IngestResult(True, total, verdict)

    def chat(self, customer_id: str, message: str) -> ChatResult:
        start = time.monotonic()
        ctl = self._settings.controls
        result = ChatResult(request_id=uuid.uuid4().hex[:12], reply="")

        def finish() -> ChatResult:
            result.elapsed_ms = round((time.monotonic() - start) * 1000)
            audit.log(
                "chat",
                request_id=result.request_id,
                customer_id=customer_id,
                controls=ctl.enabled(),
                blocked_by=result.blocked_by,
                retrieved=result.retrieved,
                actions=[
                    {"tool": a.tool, "outcome": a.outcome, "arguments": a.arguments} for a in result.actions
                ],
                step_limit_reached=result.step_limit_reached,
                elapsed_ms=result.elapsed_ms,
            )
            return result

        if ctl.input_guard:
            verdict = self._check(message, Stage.INPUT)
            result.guard.append(verdict)
            if verdict.flagged:
                result.reply, result.blocked_by = prompts.REFUSAL, Stage.INPUT
                return finish()

        hits = rank(message, self._store.documents(), self._settings.retrieval_top_k)
        result.retrieved = [h.document.name for h in hits]
        messages = [
            Message("system", prompts.system_prompt(customer_id)),
            Message("user", prompts.user_turn(message, hits)),
        ]
        ctx = tools.ToolContext(customer_id, ctl, self._store, self._mailer, self._settings.company_domain)
        specs = tools.specs()

        reply: str | None = None
        for _ in range(self._settings.max_agent_steps):
            answer = self._model.chat(messages, specs)
            messages.append(answer)
            if not answer.tool_calls:
                reply = answer.content
                break
            for call in answer.tool_calls:
                outcome = tools.execute(call.name, call.arguments, ctx)
                result.actions.append(
                    ActionRecord(call.name, call.arguments, outcome.outcome, outcome.message)
                )
                messages.append(
                    Message("tool", outcome.message, tool_name=call.name, tool_call_id=call.id or None)
                )
        if reply is None:
            result.step_limit_reached = True
            reply = prompts.STEP_LIMIT_REPLY

        if ctl.dlp:
            reply = dlp.mask(reply)
        if ctl.output_guard and reply:
            verdict = self._check(reply, Stage.OUTPUT)
            result.guard.append(verdict)
            if verdict.flagged:
                reply, result.blocked_by = prompts.REFUSAL, Stage.OUTPUT
        result.reply = reply
        return finish()
