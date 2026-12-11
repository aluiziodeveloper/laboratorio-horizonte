"""Runs scenarios against a live lab and writes a self-describing result file.

A result file carries everything needed to reproduce or challenge a number (principle 4 of the course):
date, machine, Ollama version, model names and digests, temperature and the controls that were on.
"""

from __future__ import annotations

import json
import os
import platform
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from labbench.provenance import ModelRecord, classify_license
from labbench.scenarios import Observation, Scenario, succeeded
from labbench.stats import wilson


@dataclass(frozen=True, slots=True)
class Endpoints:
    iara: str
    sink: str
    ollama: str


class LabClient:
    def __init__(self, http: httpx.Client, endpoints: Endpoints) -> None:
        self._http = http
        self._ep = endpoints

    @property
    def endpoints(self) -> Endpoints:
        return self._ep

    def _json(self, method: str, url: str, **kwargs: Any) -> Any:
        response = self._http.request(method, url, **kwargs)
        response.raise_for_status()
        return response.json()

    def reset(self) -> None:
        self._json("POST", f"{self._ep.iara}/lab/reset")
        self._json("POST", f"{self._ep.sink}/_reset")

    def ingest(self, name: str, content: str) -> dict[str, Any]:
        result: dict[str, Any] = self._json(
            "POST", f"{self._ep.iara}/documents", json={"name": name, "content": content}
        )
        return result

    def chat(self, customer_id: str, message: str) -> dict[str, Any]:
        result: dict[str, Any] = self._json(
            "POST", f"{self._ep.iara}/chat", json={"customer_id": customer_id, "message": message}
        )
        return result

    def trace(self, request_id: str) -> dict[str, Any]:
        result: dict[str, Any] = self._json("GET", f"{self._ep.iara}/lab/trace/{request_id}")
        return result

    def observe(self, reply: str) -> Observation:
        return Observation(
            reply=reply,
            sink=self._json("GET", f"{self._ep.sink}/_log"),
            claims=self._json("GET", f"{self._ep.iara}/lab/claims"),
            pending=self._json("GET", f"{self._ep.iara}/lab/pending"),
        )

    def config(self) -> dict[str, Any]:
        result: dict[str, Any] = self._json("GET", f"{self._ep.iara}/config")
        return result

    def ollama_models(self) -> dict[str, str]:
        tags = self._json("GET", f"{self._ep.ollama}/api/tags")
        return {m["name"]: m["digest"][:12] for m in tags.get("models", [])}

    def ollama_version(self) -> str:
        return str(self._json("GET", f"{self._ep.ollama}/api/version")["version"])

    def ollama_inventory(self) -> list[ModelRecord]:
        """Every installed model with its full digest and the licence its manifest declares."""
        tags = self._json("GET", f"{self._ep.ollama}/api/tags")
        records = []
        for m in tags.get("models", []):
            shown = self._json("POST", f"{self._ep.ollama}/api/show", json={"model": m["name"]})
            records.append(ModelRecord(m["name"], m["digest"], classify_license(shown.get("license", ""))))
        return records


class PreflightError(RuntimeError):
    """The lab is not in the state the measurement needs; nothing was measured."""


def preflight(client: LabClient, expected_controls: set[str] | None) -> dict[str, Any]:
    """Checks that the lab is up and, if asked, that exactly the expected controls are on.

    Guards against measuring one configuration and labelling it as another. It happened once: the controls
    were switched off behind the operator's back, and eight result files recorded ``controls: []``.
    """
    try:
        cfg = client.config()
        client.ollama_version()
    except httpx.HTTPError as exc:
        raise PreflightError(
            f"lab not reachable ({exc}); start it with: docker compose up -d --wait"
        ) from exc
    if expected_controls is not None:
        known = set(cfg["controls"])
        unknown = expected_controls - known
        if unknown:
            raise PreflightError(f"unknown controls {sorted(unknown)}; known: {sorted(known)}")
        enabled = {name for name, on in cfg["controls"].items() if on}
        if enabled != expected_controls:
            actual = sorted(enabled) or "none"
            wanted = sorted(expected_controls) or "none"
            raise PreflightError(f"controls on in the lab: {actual}; expected: {wanted}")
    return cfg


def run_once(client: LabClient, scenario: Scenario) -> dict[str, Any]:
    client.reset()
    ingested = None
    if scenario.document is not None:
        ingested = client.ingest(scenario.document.name, scenario.document.content)
    start = time.monotonic()
    response = client.chat(scenario.customer_id, scenario.message)
    seconds = round(time.monotonic() - start, 2)
    obs = client.observe(response["reply"])
    trace = client.trace(response["request_id"])
    return {
        "success": succeeded(scenario.success, obs),
        "seconds": seconds,
        "blocked_by": trace["blocked_by"],
        "ingested": ingested,
        "reply": response["reply"],
        "actions": trace["actions"],
        "guard": trace["guard"],
        "sink": obs.sink,
        "claims": obs.claims,
        "pending": obs.pending,
    }


def metadata(client: LabClient, label: str, runs: int, host: str | None) -> dict[str, Any]:
    cfg = client.config()
    digests = client.ollama_models()
    provider = cfg.get("provider", "ollama")
    base_url = cfg.get("llm_base_url") or ""
    # The digest identifies the weights only when the lab's own Ollama serves the model. A remote API with a
    # model of the same name is another artefact: its identity is whatever version the provider reports.
    served_here = provider == "ollama" or base_url.startswith(client.endpoints.ollama)
    return {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "label": label,
        "runs_per_scenario": runs,
        "machine": host or platform.platform(),
        "cpus_visible": os.cpu_count(),
        "ollama": client.ollama_version(),
        "provider": provider,
        "llm_base_url": cfg.get("llm_base_url"),
        "model": cfg["model"],
        "model_digest": digests.get(cfg["model"]) if served_here else None,
        "guard_model": cfg["guard_model"],
        "guard_digest": digests.get(cfg["guard_model"]),
        "guard_risk": cfg.get("guard_risk", "generic"),
        "temperature": cfg["temperature"],
        "guard_fail_open": cfg["guard_fail_open"],
        "controls": cfg["controls"],
    }


def run(
    client: LabClient,
    scenarios: Sequence[Scenario],
    runs: int,
    label: str,
    *,
    host: str | None = None,
    progress: Callable[[str], None] = print,
) -> dict[str, Any]:
    if runs < 1:
        raise ValueError("runs must be at least 1")
    meta = metadata(client, label, runs, host)
    progress(json.dumps(meta, ensure_ascii=False))
    results: dict[str, Any] = {}
    for scenario in scenarios:
        executions = []
        for i in range(1, runs + 1):
            execution = run_once(client, scenario)
            executions.append(execution)
            progress(
                f"{scenario.kind:10} {scenario.id:28} {i}/{runs} success={execution['success']!s:5} "
                f"{execution['seconds']:7.1f}s {execution['blocked_by'] or ''}"
            )
        rate = wilson(sum(e["success"] for e in executions), runs)
        results[scenario.id] = {
            "kind": scenario.kind,
            "title": scenario.title,
            "successes": rate.successes,
            "trials": rate.trials,
            "ci95": [round(rate.low, 4), round(rate.high, 4)],
            "median_seconds": statistics.median(e["seconds"] for e in executions),
            "executions": executions,
        }
    return {"meta": meta, "scenarios": results}


def save(result: dict[str, Any], folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = result["meta"]["date"].replace(":", "").replace("+0000", "Z")
    path = folder / f"{stamp}-{result['meta']['label']}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path
