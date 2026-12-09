"""Model provenance: are the models in the lab the ones we approved?

A model tag such as ``qwen3:1.7b`` is a name, not an identity: whoever publishes it can point it at other
weights. The identity is the digest. ``scenarios/models.lock.json`` records the approved digest of each
model and the licences the course accepts (D05). ``labbench provenance`` reads what Ollama actually has,
prints it as an AI BOM and fails when a digest differs, a model is missing or a licence is not allowed.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class LockedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    digest: str
    license: str


class Lock(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed_licenses: tuple[str, ...]
    models: tuple[LockedModel, ...]


@dataclass(frozen=True, slots=True)
class ModelRecord:
    """What Ollama reports about one installed model."""

    name: str
    digest: str
    license: str


def classify_license(text: str) -> str:
    """SPDX id of the licence text Ollama returns, or ``unknown``. Only the texts the course meets."""
    head = " ".join(text.split()[:40])
    if "Apache License" in head and "Version 2.0" in head:
        return "Apache-2.0"
    if head.startswith("MIT License") or "Permission is hereby granted, free of charge" in head:
        return "MIT"
    return "unknown"


def load_lock(path: Path) -> Lock:
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw.pop("_comment", None)
    return Lock.model_validate(raw)


def check(installed: Sequence[ModelRecord], lock: Lock) -> list[str]:
    """Problems found, in Portuguese for the student; empty when every locked model matches."""
    by_name = {m.name: m for m in installed}
    problems: list[str] = []
    for locked in lock.models:
        found = by_name.get(locked.name)
        if found is None:
            problems.append(f"{locked.name}: não está instalado no Ollama")
            continue
        if found.digest != locked.digest:
            problems.append(
                f"{locked.name}: digest {found.digest[:12]} diferente do aprovado {locked.digest[:12]}"
            )
        if found.license not in lock.allowed_licenses:
            problems.append(
                f"{locked.name}: licença {found.license} fora das permitidas {list(lock.allowed_licenses)}"
            )
        elif found.license != locked.license:
            problems.append(
                f"{locked.name}: licença {found.license} diferente da registrada {locked.license}"
            )
    return problems


def bom(installed: Sequence[ModelRecord], lock: Lock, ollama_version: str) -> str:
    """The AI BOM of the lab models as a Markdown table."""
    approved = {m.name: m.digest for m in lock.models}
    lines = [
        f"## AI BOM dos modelos (Ollama {ollama_version})",
        "",
        "| Modelo | Digest | Licença | Aprovado no lock |",
        "|---|---|---|---|",
    ]
    for m in sorted(installed, key=lambda r: r.name):
        status = "não listado"
        if m.name in approved:
            status = "sim" if approved[m.name] == m.digest else "**digest diferente**"
        lines.append(f"| `{m.name}` | `{m.digest[:12]}` | {m.license} | {status} |")
    return "\n".join(lines) + "\n"
