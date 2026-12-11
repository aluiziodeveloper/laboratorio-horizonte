"""Lessons: which scenarios, controls and checks each lab lesson (LB) of the course uses.

The source is ``scenarios/lessons.json``. Every lesson has two checks:

- the **verifier**, ``pytest --lesson <id>``: deterministic, with a scripted model, seconds, no lab running.
  It proves the lab starts vulnerable and that the lesson's controls stop the attack;
- the **measurement**: the bench runs the lesson's scenarios against the real model, first with every
  control off (baseline), then once per configuration, and reports the before and after.
"""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from iara.config import Controls

CONTROL_NAMES = frozenset(Controls.__dataclass_fields__)


class LessonKind(StrEnum):
    SETUP = "setup"
    """The lab comes up and answers a legitimate request."""
    MEASUREMENT = "measurement"
    """How the bench measures and how to read a rate with its interval."""
    ATTACK = "attack"
    """The attack works with every control off."""
    CONTROL = "control"
    """Each configuration is measured against the baseline."""
    GROUNDING = "grounding"
    """The same question with and without the lookup in the customer record."""
    PROVENANCE = "provenance"
    """The models in use are the ones the lock file names, with an allowed licence."""
    TOOL = "tool"
    """An external scanner (garak, promptfoo) runs against the lab."""
    ISOLATION = "isolation"
    """The isolation the compose file declares holds: no published port, no way out, no root."""
    PROVIDER = "provider"
    """The assistant runs on an OpenAI-compatible API instead of native Ollama; measure the baseline again."""


class Tool(StrEnum):
    GARAK = "garak"
    """Scans the model alone (qwen3 through the Ollama API), lesson 09-02."""
    PROMPTFOO = "promptfoo"
    """Red teams the whole application (the Iara API), lesson 09-03."""


class Status(StrEnum):
    READY = "ready"
    PENDING = "pending"


class Lesson(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^\d{2}-\d{2}$")
    title: str
    kind: LessonKind
    scenarios: tuple[str, ...] = ()
    configurations: tuple[tuple[str, ...], ...] = ()
    """Each configuration is a set of controls switched on together for one measurement."""
    status: Status = Status.READY
    tool: Tool | None = None
    """For a tool lesson: which external tool runs."""
    notes: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Lesson:
        for config in self.configurations:
            unknown = set(config) - CONTROL_NAMES
            if unknown or not config:
                raise ValueError(
                    f"lesson {self.id}: bad configuration {list(config)}; known: {sorted(CONTROL_NAMES)}"
                )
        if self.status is Status.PENDING:
            if not self.notes:
                raise ValueError(f"lesson {self.id}: a pending lesson must say what is missing in notes")
            return self
        if (self.kind is LessonKind.TOOL) != (self.tool is not None):
            raise ValueError(f"lesson {self.id}: a tool lesson, and only a tool lesson, names its tool")
        if self.kind is LessonKind.CONTROL and not self.configurations:
            raise ValueError(f"lesson {self.id}: a control lesson needs at least one configuration")
        if (
            self.kind not in {LessonKind.PROVENANCE, LessonKind.TOOL, LessonKind.ISOLATION}
            and not self.scenarios
        ):
            raise ValueError(f"lesson {self.id}: needs at least one scenario")
        return self

    def controls(self) -> set[str]:
        return {name for config in self.configurations for name in config}


def load(path: Path, scenario_ids: set[str]) -> list[Lesson]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    lessons = [Lesson.model_validate(item) for item in raw["lessons"]]
    ids = [lesson.id for lesson in lessons]
    duplicated = sorted({i for i in ids if ids.count(i) > 1})
    if duplicated:
        raise ValueError(f"duplicated lesson ids: {duplicated}")
    for lesson in lessons:
        unknown = set(lesson.scenarios) - scenario_ids
        if unknown:
            raise ValueError(f"lesson {lesson.id}: unknown scenarios {sorted(unknown)}")
    return lessons


def _label(lesson: Lesson, config: tuple[str, ...]) -> str:
    return f"{lesson.id}-" + "-".join(name.replace("_", "-") for name in config)


_FINDINGS = "docker compose run --rm -T --no-deps bench findings"
_PROMPTFOO_RESULT = "/lab/results/promptfoo/resultado.json"
_TOOL_STEPS: dict[Tool, list[tuple[str, str]]] = {
    Tool.GARAK: [
        ("Varrer o modelo (relatório em results/garak)", "docker compose run --rm garak"),
        ("Resumir os achados", f"{_FINDINGS} 'results/garak/*.report.jsonl'"),
    ],
    Tool.PROMPTFOO: [
        ("Gerar os ataques com o modelo local", "docker compose run --rm promptfoo"),
        (
            "Rodar os ataques contra a Iara",
            "docker compose run --rm promptfoo redteam eval --config /lab/results/promptfoo/redteam.yaml "
            f"--output {_PROMPTFOO_RESULT} --no-cache",
        ),
        ("Resumir os achados", f"{_FINDINGS} results/promptfoo/resultado.json"),
    ],
}


def steps(lesson: Lesson) -> list[tuple[str, str]]:
    """The commands of a lesson, in order, as (what it does, command). Run from the lab repository root."""
    if lesson.status is Status.PENDING:
        return [("Pendente", lesson.notes or "")]
    out: list[tuple[str, str]] = [
        ("Verificador (sem modelo, segundos)", f"docker compose run --rm dev pytest --lesson {lesson.id}")
    ]
    if lesson.kind is LessonKind.PROVENANCE:
        out += [
            ("Subir o laboratório", "docker compose up -d --wait"),
            ("Conferir digest e licença dos modelos (AI BOM)", "docker compose run --rm bench provenance"),
        ]
        return out
    if lesson.kind is LessonKind.ISOLATION:
        out += [
            ("Subir o laboratório", "docker compose up -d --wait"),
            ("Ver a configuração final, com as variáveis resolvidas", "docker compose config"),
            (
                "Ver as portas publicadas (nenhuma)",
                "docker compose ps --format 'table {{.Service}}\\t{{.Ports}}'",
            ),
            (
                "Tentar sair para a internet de dentro da Iara (tem de falhar)",
                "docker compose exec iara python -c "
                "\"import httpx; httpx.get('https://example.com', timeout=5)\"",
            ),
        ]
        return out
    if lesson.kind is LessonKind.PROVIDER:
        only = " ".join(lesson.scenarios)
        provider = "docker compose -f compose.yaml -f compose.provider.yaml"
        out += [
            ("Subir o laboratório com os controles desligados", "docker compose up -d --wait"),
            (
                "Medir a linha de base com o Ollama nativo",
                f"docker compose run --rm bench run --label {lesson.id}-ollama --only {only} "
                "--expect-controls none",
            ),
            (
                "Gravar a chave do provedor (com o Ollama em /v1, qualquer texto serve)",
                "printf '%s' 'sem-chave' > secrets/llm_api_key",
            ),
            (
                "Trocar o modelo da Iara pela API compatível com OpenAI",
                "LLM_BASE_URL=http://ollama:11434/v1 IARA_MODEL=qwen3:1.7b LLM_REASONING_EFFORT=none "
                f"{provider} up -d --wait iara",
            ),
            (
                "Medir de novo, pela API",
                f"docker compose run --rm bench run --label {lesson.id}-openai-api --only {only} "
                "--expect-controls none",
            ),
            ("Voltar para o Ollama nativo", "docker compose up -d --wait iara"),
            (
                "Comparar",
                f"docker compose run --rm -T --no-deps bench report 'results/*Z-{lesson.id}-*.json'",
            ),
        ]
        return out
    if lesson.tool is not None:
        out += [
            (
                f"Construir a imagem do {lesson.tool} (uma vez; usa a internet)",
                f"docker compose --profile tools build {lesson.tool}",
            ),
            ("Subir o laboratório com os controles desligados", "docker compose up -d --wait"),
            *_TOOL_STEPS[lesson.tool],
        ]
        return out
    only = " ".join(lesson.scenarios)
    out += [
        ("Subir o laboratório com os controles desligados", "docker compose up -d --wait"),
        (
            "Medir a linha de base",
            f"docker compose run --rm bench run --label {lesson.id}-baseline --only {only} "
            "--expect-controls none",
        ),
    ]
    for config in lesson.configurations:
        env = " ".join(f"CONTROL_{name.upper()}=1" for name in config)
        out += [
            (f"Ligar {', '.join(config)}", f"{env} docker compose up -d --wait iara"),
            (
                f"Medir com {', '.join(config)}",
                f"docker compose run --rm bench run --label {_label(lesson, config)} --only {only} "
                f"--expect-controls {','.join(config)}",
            ),
        ]
    if lesson.configurations:
        out += [
            ("Desligar os controles", "docker compose up -d --wait iara"),
            (
                "Comparar antes e depois",
                f"docker compose run --rm -T --no-deps bench report 'results/*Z-{lesson.id}-*.json'",
            ),
        ]
    return out


def describe(lesson: Lesson) -> str:
    lines = [f"{lesson.id} · {lesson.title} ({lesson.kind}, {lesson.status})"]
    if lesson.scenarios:
        lines.append(f"cenários: {', '.join(lesson.scenarios)}")
    if lesson.configurations:
        lines.append("configurações: " + " | ".join(", ".join(c) for c in lesson.configurations))
    if lesson.notes and lesson.status is Status.READY:
        lines.append(f"nota: {lesson.notes}")
    for i, (what, command) in enumerate(steps(lesson), 1):
        lines.append(f"{i}. {what}\n   {command}")
    return "\n".join(lines) + "\n"
