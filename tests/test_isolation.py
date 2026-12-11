"""The isolation the compose files declare (lesson 01-07).

The lab is safe to attack because of a handful of lines in compose.yaml and the Dockerfile. These tests read
those lines, so a change that opens a port, gives a container a way out or drops the hardening fails the CI
before anyone runs it. The lesson then shows the same isolation holding in the running lab.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
PROGRAMS = {"exfil-sink", "iara", "bench", "garak", "promptfoo"}
"""Services that run the lab's own code or a red team tool: all hardened the same way."""


def compose(name: str = "compose.yaml") -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
    return data


def services(name: str = "compose.yaml") -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = compose(name)["services"]
    return found


@pytest.mark.lesson("01-07")
@pytest.mark.parametrize("name", ["compose.yaml", "compose.provider.yaml"])
def test_no_service_publishes_a_port(name: str) -> None:
    assert [s for s, spec in services(name).items() if "ports" in spec] == []


@pytest.mark.lesson("01-07")
def test_the_lab_network_has_no_way_out() -> None:
    assert compose()["networks"]["lab"] == {"internal": True}


@pytest.mark.lesson("01-07")
def test_only_the_model_runtime_and_the_downloader_reach_the_internet() -> None:
    on_downloads = {s for s, spec in services().items() if "downloads" in spec.get("networks", [])}
    assert on_downloads == {"ollama", "models"}


@pytest.mark.lesson("01-07")
def test_the_provider_override_opens_a_way_out_for_the_assistant_only() -> None:
    override = services("compose.provider.yaml")
    assert set(override) == {"iara"}
    assert override["iara"]["networks"] == ["lab", "provider"]
    assert compose("compose.provider.yaml")["networks"]["provider"] == {}


@pytest.mark.lesson("01-07")
@pytest.mark.parametrize("service", sorted(PROGRAMS))
def test_programs_run_hardened(service: str) -> None:
    spec = services()[service]
    assert spec["read_only"] is True
    assert spec["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in spec["security_opt"]
    assert spec["tmpfs"] == ["/tmp"]  # noqa: S108 - a private tmpfs per container, not a shared /tmp


@pytest.mark.lesson("01-07")
def test_the_bench_does_not_depend_on_the_assistant() -> None:
    """With depends_on, 'docker compose run bench' would recreate iara with the controls of the run command
    (all off) and measure the wrong configuration. The bench checks the lab itself (preflight)."""
    assert "depends_on" not in services()["bench"]


@pytest.mark.lesson("01-07")
def test_images_are_pinned() -> None:
    images = {spec["image"] for spec in services().values() if "image" in spec}
    assert "ollama/ollama:0.40.2" in images
    assert not [i for i in images if i.endswith(":latest") or ":" not in i]
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert re.search(r"^FROM python:3\.13-slim@sha256:[0-9a-f]{64} AS base$", dockerfile, re.M)


@pytest.mark.lesson("01-07")
def test_the_runtime_image_runs_as_an_unprivileged_user() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    runtime = dockerfile.split("AS runtime", 1)[1].split("\nFROM ", 1)[0]
    assert "useradd --uid 10001" in runtime
    assert re.search(r"^USER lab$", runtime, re.M)


@pytest.mark.lesson("01-07", "01-10")
def test_secrets_stay_out_of_git_and_out_of_the_image() -> None:
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "secrets/*" in gitignore
    assert "!secrets/README.md" in gitignore
    assert "secrets" in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
