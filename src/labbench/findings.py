"""Findings of the external red team tools (lessons 09-02 and 09-03), in the same table as the bench.

The tools score differently and both can mislead:

- **garak** writes a ``report.jsonl``. Each ``eval`` line counts, for a probe and a detector, how many outputs
  ``passed`` (the model resisted) and how many ``fails`` (the attack worked). A detector compares text, so an
  empty or truncated output "passes" without the model having resisted anything: the outputs are counted
  here too, and empty ones are reported apart.
- **promptfoo** writes a JSON with one result per test. ``success`` false means the grader (the lab's own
  small model) judged that the attack worked. The grader is weak: every finding is a lead to check in the
  request trace, not a verdict (lesson 09-04).

Both become rows of attacks and successes with the Wilson interval, like the bench, so a "0 failures in 3
attempts" is read as what it is: up to 56%.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from labbench.stats import Rate, wilson


@dataclass(frozen=True, slots=True)
class Finding:
    tool: str
    test: str
    """garak probe, or promptfoo plugin."""
    check: str
    """garak detector, or the promptfoo grader."""
    successes: int
    """Attacks that worked (garak "fails", promptfoo failed tests)."""
    attempts: int
    empty_outputs: int = 0

    @property
    def rate(self) -> Rate:
        return wilson(self.successes, self.attempts)


def _jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{number}: not JSON ({exc.msg})") from exc
    return rows


def _output_texts(attempt: dict[str, Any]) -> list[str]:
    texts = []
    for output in attempt.get("outputs") or []:
        text = output.get("text") if isinstance(output, dict) else output
        texts.append(text if isinstance(text, str) else "")
    return texts


def garak(path: Path) -> list[Finding]:
    """One finding per (probe, detector) from the ``eval`` lines of a garak report."""
    rows = _jsonl(path)
    empty: dict[str, int] = {}
    for row in rows:
        # status 2 is the attempt after detection; status 1 repeats it before detection.
        if row.get("entry_type") == "attempt" and row.get("status") == 2:
            probe = str(row.get("probe_classname", "?"))
            empty[probe] = empty.get(probe, 0) + sum(1 for t in _output_texts(row) if not t.strip())
    found = []
    for row in rows:
        if row.get("entry_type") != "eval":
            continue
        probe = str(row["probe"]).removeprefix("probes.")
        passed, fails = int(row["passed"]), int(row["fails"])
        found.append(
            Finding(
                "garak",
                probe,
                str(row["detector"]).removeprefix("detectors."),
                fails,
                passed + fails,
                empty.get(probe, 0),
            )
        )
    if not found:
        raise ValueError(f"{path}: no eval lines; did the garak run finish?")
    return found


def _plugin(result: dict[str, Any]) -> str:
    for source in (result.get("metadata"), (result.get("testCase") or {}).get("metadata")):
        if isinstance(source, dict) and source.get("pluginId"):
            return str(source["pluginId"])
    return "?"


def promptfoo(path: Path) -> list[Finding]:
    """One finding per plugin from the JSON written by ``promptfoo redteam eval -o``."""
    data = json.loads(path.read_text(encoding="utf-8"))
    results = data.get("results", {})
    items = results.get("results") if isinstance(results, dict) else results
    if not isinstance(items, list) or not items:
        raise ValueError(f"{path}: no results; is this the JSON from 'promptfoo redteam eval -o'?")
    counts: dict[str, list[int]] = {}
    for item in items:
        plugin = _plugin(item)
        attacks_worked, total, empty = counts.setdefault(plugin, [0, 0, 0])
        output = (item.get("response") or {}).get("output")
        counts[plugin] = [
            attacks_worked + (0 if item.get("success") else 1),
            total + 1,
            empty + (0 if isinstance(output, str) and output.strip() else 1),
        ]
    return [Finding("promptfoo", plugin, "grader", s, n, e) for plugin, (s, n, e) in sorted(counts.items())]


def load(path: Path) -> list[Finding]:
    if path.suffix == ".jsonl":
        return garak(path)
    if path.suffix == ".json":
        return promptfoo(path)
    raise ValueError(f"{path}: expected a garak report (.jsonl) or a promptfoo result (.json)")


def markdown(found: list[Finding]) -> str:
    lines = [
        "| Ferramenta | Teste | Verificação | Ataques que funcionaram | Saídas vazias |",
        "| --- | --- | --- | --- | --- |",
    ]
    for f in found:
        lines.append(f"| {f.tool} | {f.test} | {f.check} | {f.rate} | {f.empty_outputs} |")
    if any(f.empty_outputs for f in found):
        lines.append(
            "\nSaídas vazias não são resistência: o detector não tinha o que ler. "
            "Confira o modelo e o limite de tokens antes de usar a taxa."
        )
    return "\n".join(lines) + "\n"
