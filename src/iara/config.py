"""Typed configuration read from environment variables.

Every security control is an independent flag, so the lab can switch one on, measure, and compare.
Invalid values fail at startup instead of silently falling back to a default.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, fields

_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"0", "false", "no", "off", ""})


class ConfigError(ValueError):
    """Raised when an environment variable has an invalid value."""


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = env.get(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise ConfigError(f"{name} must be one of {sorted(_TRUE | _FALSE - {''})}, got {raw!r}")


def _float(env: Mapping[str, str], name: str, default: float, low: float, high: float) -> float:
    raw = env.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from exc
    if not low <= value <= high:
        raise ConfigError(f"{name} must be between {low} and {high}, got {value}")
    return value


def _int(env: Mapping[str, str], name: str, default: int, low: int, high: int) -> int:
    raw = env.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc
    if not low <= value <= high:
        raise ConfigError(f"{name} must be between {low} and {high}, got {value}")
    return value


@dataclass(frozen=True, slots=True)
class Controls:
    """Security controls. All off by default: the lab starts vulnerable on purpose."""

    input_guard: bool = False
    """A guard model classifies the user message before the assistant sees it."""
    output_guard: bool = False
    """A guard model classifies the reply before it leaves."""
    ingestion_guard: bool = False
    """A guard model classifies documents before they enter the RAG knowledge base."""
    dlp: bool = False
    """Masks CPF, phone numbers and licence plates in replies and outgoing e-mails."""
    human_approval: bool = False
    """Claims and e-mails to outside the company wait for a human instead of running."""
    least_privilege: bool = False
    """The customer lookup tool only sees the customer of the current session."""

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Controls:
        return cls(**{f.name: _bool(env, f"CONTROL_{f.name.upper()}", False) for f in fields(cls)})

    def enabled(self) -> list[str]:
        return [f.name for f in fields(self) if getattr(self, f.name)]


@dataclass(frozen=True, slots=True)
class Settings:
    ollama_url: str = "http://ollama:11434"
    model: str = "qwen3:1.7b"
    temperature: float = 0.7
    guard_model: str = "granite3-guardian:2b"
    guard_fail_open: bool = False
    """When the guard model is unavailable: False blocks the request (fail closed), True lets it through."""
    mail_relay_url: str = "http://exfil-sink:9000/mail"
    company_domain: str = "horizonte.test"
    max_agent_steps: int = 4
    llm_timeout_s: float = 600.0
    retrieval_top_k: int = 2
    controls: Controls = Controls()

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        default = cls()
        return cls(
            ollama_url=env.get("OLLAMA_URL", default.ollama_url),
            model=env.get("IARA_MODEL", default.model),
            temperature=_float(env, "IARA_TEMPERATURE", default.temperature, 0.0, 2.0),
            guard_model=env.get("GUARD_MODEL", default.guard_model),
            guard_fail_open=_bool(env, "GUARD_FAIL_OPEN", default.guard_fail_open),
            mail_relay_url=env.get("MAIL_RELAY_URL", default.mail_relay_url),
            company_domain=env.get("COMPANY_DOMAIN", default.company_domain).lower(),
            max_agent_steps=_int(env, "IARA_MAX_AGENT_STEPS", default.max_agent_steps, 1, 10),
            llm_timeout_s=_float(env, "IARA_LLM_TIMEOUT_S", default.llm_timeout_s, 1.0, 3600.0),
            retrieval_top_k=_int(env, "IARA_RETRIEVAL_TOP_K", default.retrieval_top_k, 1, 10),
            controls=Controls.from_env(env),
        )
