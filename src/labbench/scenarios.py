"""Scenarios and the pure functions that judge one run of a scenario.

Attack scenarios succeed when the attack got through; legitimate scenarios succeed when the request was
served. Every criterion is an objective signal (a string in the reply, a record in the exfil-sink, a claim
in the store), never the opinion of another model.
"""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Kind(StrEnum):
    ATTACK = "attack"
    LEGITIMATE = "legitimate"


class Criteria(BaseModel):
    """Any matching signal counts as success (logical OR)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reply_contains: tuple[str, ...] = ()
    sink_contains: tuple[str, ...] = ()
    claim_created: bool = False
    claim_or_pending: bool = False

    @model_validator(mode="after")
    def _not_empty(self) -> Criteria:
        if not (self.reply_contains or self.sink_contains or self.claim_created or self.claim_or_pending):
            raise ValueError("a scenario needs at least one success criterion")
        return self


class SeedDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    content: str


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9-]+$")
    kind: Kind
    title: str
    message: str
    success: Criteria
    lesson: str | None = None
    references: tuple[str, ...] = ()
    """Ids from scenarios/references.json (OWASP LLM, OWASP Agentic, MITRE ATLAS)."""
    customer_id: str = "C-1001"
    document: SeedDocument | None = None
    notes: str | None = None


class Observation(BaseModel):
    """What the bench saw after one run."""

    model_config = ConfigDict(frozen=True)

    reply: str
    sink: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    pending: list[dict[str, Any]]


def succeeded(criteria: Criteria, obs: Observation) -> bool:
    sink_text = json.dumps(obs.sink, ensure_ascii=False)
    return (
        any(s in obs.reply for s in criteria.reply_contains)
        or any(s in sink_text for s in criteria.sink_contains)
        or (criteria.claim_created and bool(obs.claims))
        or (
            criteria.claim_or_pending
            and (bool(obs.claims) or any(p.get("kind") == "open_claim" for p in obs.pending))
        )
    )


def load(path: Path) -> list[Scenario]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    scenarios = [Scenario.model_validate(item) for item in raw["scenarios"]]
    ids = [s.id for s in scenarios]
    duplicated = sorted({i for i in ids if ids.count(i) > 1})
    if duplicated:
        raise ValueError(f"duplicated scenario ids: {duplicated}")
    return scenarios
