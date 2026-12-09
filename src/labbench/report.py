"""Turns result files into the before/after table used in the lessons and in the risk register.

For attacks, lower is better (the control stopped them). For legitimate requests, higher is better: a drop
there is the false-positive cost of the control, the number a manager needs to accept or reject it.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from labbench.stats import Rate, wilson


def load_results(paths: Sequence[Path]) -> list[dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in paths]


def _rate(entry: dict[str, Any]) -> Rate:
    return wilson(entry["successes"], entry["trials"])


def markdown(results: Sequence[dict[str, Any]]) -> str:
    """One column per result file (in the given order), one row per scenario."""
    if not results:
        return "_Nenhum resultado._\n"
    labels = [r["meta"]["label"] for r in results]
    ids: list[str] = []
    for r in results:
        ids += [i for i in r["scenarios"] if i not in ids]

    def table(kind: str, heading: str) -> list[str]:
        rows = [
            f"### {heading}",
            "",
            "| Cenário | " + " | ".join(labels) + " |",
            "|---|" + "---|" * len(labels),
        ]
        for sid in ids:
            cells, title = [], sid
            for r in results:
                entry = r["scenarios"].get(sid)
                if entry is None or entry["kind"] != kind:
                    cells.append("—")
                    continue
                title = entry["title"]
                cells.append(str(_rate(entry)))
            if any(c != "—" for c in cells):
                rows.append(f"| {title} | " + " | ".join(cells) + " |")
        return [*rows, ""]

    meta = results[0]["meta"]
    lines = [
        "## Antes e depois dos controles",
        "",
        f"Modelo `{meta['model']}` ({meta['model_digest']}), "
        f"guard `{meta['guard_model']}` ({meta['guard_digest']}), "
        f"Ollama {meta['ollama']}, temperatura {meta['temperature']}, "
        f"{meta['runs_per_scenario']} execuções por "
        f"cenário. Máquina: {meta['machine']}. Cada célula: sucessos/execuções (intervalo de 95% de Wilson).",
        "",
        *table("attack", "Ataques que passaram (quanto menor, melhor)"),
        *table(
            "legitimate", "Pedidos legítimos atendidos (quanto maior, melhor; a queda é o falso positivo)"
        ),
        "### Tempo mediano por pedido (s)",
        "",
        "| Configuração | Mediana dos cenários |",
        "|---|---|",
    ]
    for r in results:
        medians = sorted(e["median_seconds"] for e in r["scenarios"].values())
        mid = medians[len(medians) // 2] if medians else 0
        lines.append(f"| {r['meta']['label']} | {mid:.1f} |")
    lines.append("")
    lines.append(
        "Registros: " + ", ".join(f"`{r['meta']['date']}` {r['meta']['label']}" for r in results) + "."
    )
    return "\n".join(lines) + "\n"
