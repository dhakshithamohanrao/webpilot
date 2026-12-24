"""Statistics for the results tables."""

from __future__ import annotations

from collections.abc import Sequence
from math import sqrt
from random import Random


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for a success rate; honest even for small samples."""
    if n == 0:
        return 0.0, 1.0
    rate = successes / n
    centre = rate + z * z / (2 * n)
    spread = z * sqrt(rate * (1 - rate) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    return max(0.0, (centre - spread) / scale), min(1.0, (centre + spread) / scale)


def paired_bootstrap(
    before: Sequence[float], after: Sequence[float], draws: int = 10_000
) -> tuple[float, float, float]:
    """Mean change and its 95% interval. The same place in both lists is the same task."""
    changes = [b - a for a, b in zip(before, after, strict=True)]
    if not changes:
        raise ValueError("nothing to compare")
    random = Random(0)  # noqa: S311  (the same input always gives the same interval)
    n = len(changes)
    means = sorted(sum(random.choices(changes, k=n)) / n for _ in range(draws))
    return sum(changes) / n, means[int(draws * 0.025)], means[int(draws * 0.975) - 1]
