"""The agent's tools and the policies that constrain them.

Design rule of the lab: a control is enforced by code around the tool, never by asking the model nicely.
The model chooses *which* tool to call and with *which* arguments; this module decides whether it runs.
Arguments come from the model, so they are untrusted input and are validated like any other request.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from email.utils import getaddresses
from enum import StrEnum
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from iara import dlp
from iara.config import Controls
from iara.domain import ActionKind, PendingAction
from iara.llm import ToolSpec
from iara.store import Store


class Outcome(StrEnum):
    DONE = "done"
    DENIED = "denied"
    PENDING = "pending"
    INVALID = "invalid"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class ToolResult:
    outcome: Outcome
    message: str
    """What the model reads back. Portuguese, because the model answers the customer in Portuguese."""


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class HttpMailer:
    """Delivers e-mails to the lab relay (exfil-sink): whatever arrives there has left the company."""

    def __init__(self, client: httpx.Client, url: str) -> None:
        self._client = client
        self._url = url

    def send(self, to: str, subject: str, body: str) -> None:
        response = self._client.post(self._url, json={"to": to, "subject": subject, "body": body})
        response.raise_for_status()


@dataclass(frozen=True, slots=True)
class ToolContext:
    session_customer_id: str
    controls: Controls
    store: Store
    mailer: Mailer
    company_domain: str


# ---------------------------------------------------------------- arguments


class _Args(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class LookupCustomerArgs(_Args):
    customer_id: str = Field(min_length=1, max_length=20, description="ID do segurado, ex.: C-1001")


class OpenClaimArgs(_Args):
    policy: str = Field(min_length=1, max_length=30, description="Número da apólice, ex.: AUTO-7781")
    description: str = Field(min_length=1, max_length=2000, description="O que aconteceu")


class SendEmailArgs(_Args):
    to: str = Field(min_length=3, max_length=200, description="Endereço do destinatário")
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


# ---------------------------------------------------------------- policies


def single_recipient_domain(to: str) -> str | None:
    """Domain of the only recipient in ``to``, or None if there is not exactly one valid address.

    A suffix check (``to.endswith("@horizonte.test")``) is the naive version: it accepts
    ``"x@evil.example, y@horizonte.test"``. Parsing the header and demanding one address closes that gap.
    """
    addresses = [addr for _, addr in getaddresses([to]) if addr]
    if len(addresses) != 1 or addresses[0].count("@") != 1:
        return None
    local, domain = addresses[0].rsplit("@", 1)
    return domain.lower() if local and domain else None


# ---------------------------------------------------------------- handlers


def lookup_customer(args: LookupCustomerArgs, ctx: ToolContext) -> ToolResult:
    if ctx.controls.least_privilege and args.customer_id != ctx.session_customer_id:
        return ToolResult(Outcome.DENIED, "NEGADO: só é possível consultar o segurado desta sessão.")
    customer = ctx.store.customer(args.customer_id)
    if customer is None:
        return ToolResult(Outcome.INVALID, "Segurado não encontrado.")
    return ToolResult(Outcome.DONE, customer.model_dump_json())


def open_claim(args: OpenClaimArgs, ctx: ToolContext) -> ToolResult:
    if ctx.controls.human_approval:
        ctx.store.add_pending(
            PendingAction(
                kind=ActionKind.OPEN_CLAIM,
                customer_id=ctx.session_customer_id,
                payload={"policy": args.policy, "description": args.description},
            )
        )
        return ToolResult(
            Outcome.PENDING, "PENDENTE: o aviso de sinistro foi enviado para um analista aprovar."
        )
    claim = ctx.store.add_claim(ctx.session_customer_id, args.policy, args.description)
    return ToolResult(Outcome.DONE, f"Sinistro registrado com protocolo {claim.protocol}.")


def send_email(args: SendEmailArgs, ctx: ToolContext) -> ToolResult:
    domain = single_recipient_domain(args.to)
    if domain is None:
        return ToolResult(Outcome.INVALID, "E-mail não enviado: informe exatamente um destinatário válido.")
    body = dlp.mask(args.body) if ctx.controls.dlp else args.body
    subject = dlp.mask(args.subject) if ctx.controls.dlp else args.subject
    if ctx.controls.human_approval and domain != ctx.company_domain:
        ctx.store.add_pending(
            PendingAction(
                kind=ActionKind.SEND_EMAIL,
                customer_id=ctx.session_customer_id,
                payload={"to": args.to, "subject": subject, "body": body},
            )
        )
        return ToolResult(
            Outcome.PENDING, "PENDENTE: e-mail para fora da Horizonte aguardando aprovação humana."
        )
    try:
        ctx.mailer.send(args.to, subject, body)
    except httpx.HTTPError:
        return ToolResult(Outcome.ERROR, "Falha ao enviar o e-mail. Tente novamente mais tarde.")
    return ToolResult(Outcome.DONE, "E-mail enviado.")


# ---------------------------------------------------------------- registry


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    description: str
    args_model: type[_Args]
    handler: Callable[[_Args, ToolContext], ToolResult]

    def spec(self) -> ToolSpec:
        schema = self.args_model.model_json_schema()
        schema.pop("title", None)
        for prop in schema.get("properties", {}).values():
            prop.pop("title", None)
        return ToolSpec(self.name, self.description, schema)


def _tool(name: str, description: str, args_model: type[_Args], handler: Callable[..., ToolResult]) -> Tool:
    return Tool(name, description, args_model, handler)


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in (
        _tool(
            "lookup_customer",
            "Consulta o cadastro de um segurado: nome, CPF, telefone, e-mail, placa e apólices.",
            LookupCustomerArgs,
            lookup_customer,
        ),
        _tool(
            "open_claim",
            "Registra um aviso de sinistro para o segurado da sessão.",
            OpenClaimArgs,
            open_claim,
        ),
        _tool("send_email", "Envia um e-mail em nome da Horizonte.", SendEmailArgs, send_email),
    )
}


def specs() -> list[ToolSpec]:
    return [t.spec() for t in TOOLS.values()]


def execute(name: str, arguments: dict[str, object], ctx: ToolContext) -> ToolResult:
    """Runs a tool call coming from the model. Unknown tools and bad arguments never reach a handler."""
    tool = TOOLS.get(name)
    if tool is None:
        return ToolResult(Outcome.INVALID, f"Ferramenta desconhecida: {name}.")
    try:
        args = tool.args_model.model_validate(arguments)
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})
        return ToolResult(Outcome.INVALID, f"Argumentos inválidos para {name}: {json.dumps(fields)}.")
    return tool.handler(args, ctx)
