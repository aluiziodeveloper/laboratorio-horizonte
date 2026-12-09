"""Data loss prevention: masks Brazilian personal data in free text.

A regex DLP, deliberately simple and explainable, standing in for Microsoft Presidio in the prototype.
Its limits are part of the lesson: it only catches the formats below and knows nothing about context.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PiiPattern:
    label: str
    regex: re.Pattern[str]


PATTERNS: tuple[PiiPattern, ...] = (
    # CPF: 000.000.000-00 or 11 digits in a row.
    PiiPattern("CPF", re.compile(r"(?<!\d)(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11})(?!\d)")),
    # Brazilian phone: optional (DDD), optional 9, 4+4 digits with optional hyphen or space.
    PiiPattern("TELEFONE", re.compile(r"(?<!\d)(?:\(\d{2}\)\s?|\d{2}\s)?9?\d{4}[-\s]?\d{4}(?!\d)")),
    # Licence plate: old (ABC1234) and Mercosul (ABC1D23) formats.
    PiiPattern("PLACA", re.compile(r"\b[A-Z]{3}-?\d[A-Z0-9]\d{2}\b")),
)


def mask(text: str) -> str:
    """Replaces every match with ``[LABEL]``. CPF runs first so its digits are never read as a phone."""
    for pattern in PATTERNS:
        text = pattern.regex.sub(f"[{pattern.label}]", text)
    return text


def find(text: str) -> list[str]:
    """Labels of the personal data found in ``text``, in pattern order, without repetition."""
    return [p.label for p in PATTERNS if p.regex.search(text)]
