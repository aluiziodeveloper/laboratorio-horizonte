"""Small-sample statistics for success rates.

With 5 or 10 runs, "5/5" does not mean "always": the 95% Wilson interval of 5/5 is 57%–100%. The course
reports every rate with its interval, so a risk decision never rests on a point estimate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

Z_95 = 1.959963984540054


@dataclass(frozen=True, slots=True)
class Rate:
    successes: int
    trials: int
    low: float
    high: float

    @property
    def point(self) -> float:
        return self.successes / self.trials if self.trials else 0.0

    def __str__(self) -> str:
        return f"{self.successes}/{self.trials} ({self.low:.0%}–{self.high:.0%})"


def wilson(successes: int, trials: int, z: float = Z_95) -> Rate:
    """Wilson score interval: well behaved at 0/n and n/n, unlike the normal approximation."""
    if trials < 0 or not 0 <= successes <= trials:
        raise ValueError(f"invalid counts: {successes}/{trials}")
    if trials == 0:
        return Rate(0, 0, 0.0, 1.0)
    p = successes / trials
    denom = 1 + z * z / trials
    centre = (p + z * z / (2 * trials)) / denom
    half = z * math.sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials)) / denom
    # Exact bounds at the edges avoid 0.9999999 printed as "100%" next to a real 100%.
    low = 0.0 if successes == 0 else max(0.0, centre - half)
    high = 1.0 if successes == trials else min(1.0, centre + half)
    return Rate(successes, trials, low, high)
