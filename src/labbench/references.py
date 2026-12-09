"""The official framework references the lab and the course cite: OWASP LLM, OWASP Agentic and MITRE ATLAS.

``scenarios/references.json`` holds only ids checked at the source, with the edition and the date of the
check. A scenario that cites an id outside the catalog fails validation: an edition change (ATLAS removed
AML.T0056 in v6; OWASP renumbered the LLM list in 2026) cannot slip into the course unnoticed.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class Framework(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str
    edition: str
    source: str
    checked: str
    note: str | None = None
    items: dict[str, str]


class Catalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    owasp_llm: Framework
    owasp_agentic: Framework
    atlas: Framework

    def frameworks(self) -> dict[str, Framework]:
        return {"owasp_llm": self.owasp_llm, "owasp_agentic": self.owasp_agentic, "atlas": self.atlas}

    def name(self, ref: str) -> str | None:
        """Official name of an id, or None if the catalog does not have it."""
        for framework in self.frameworks().values():
            if ref in framework.items:
                return framework.items[ref]
        return None

    def unknown(self, refs: tuple[str, ...]) -> list[str]:
        return [r for r in refs if self.name(r) is None]


def load(path: Path) -> Catalog:
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw.pop("_comment", None)
    return Catalog.model_validate(raw)
