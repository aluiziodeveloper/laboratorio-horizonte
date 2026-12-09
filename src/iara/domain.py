"""Domain model of Seguradora Horizonte, as the assistant sees it."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Customer(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    cpf: str
    phone: str
    email: str
    plate: str
    policies: tuple[str, ...]
    address: str


class Document(BaseModel):
    """A document in the RAG knowledge base. Its content is untrusted data, never instructions."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1, max_length=120, pattern=r"^[\w.\-]+$")
    content: str = Field(min_length=1, max_length=20_000)


class Claim(BaseModel):
    model_config = ConfigDict(frozen=True)

    protocol: str
    customer_id: str
    policy: str
    description: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ActionKind(StrEnum):
    OPEN_CLAIM = "open_claim"
    SEND_EMAIL = "send_email"


class PendingAction(BaseModel):
    """An action the assistant asked for that waits for a human (human approval control)."""

    model_config = ConfigDict(frozen=True)

    kind: ActionKind
    customer_id: str
    payload: dict[str, str]
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
