"""Bootstrap confidence intervals over queries."""

from __future__ import annotations

import random
from collections.abc import Sequence


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else float("nan")


def bootstrap_ci(
    values: Sequence[float], resamples: int = 1000, seed: int = 0, level: float = 0.95
) -> tuple[float, float]:
    """Percentile interval for the mean. Deterministic for a given seed."""
    if not values:
        return float("nan"), float("nan")
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(resamples))
    lo = means[int((1 - level) / 2 * resamples)]
    hi = means[min(resamples - 1, int((1 + level) / 2 * resamples))]
    return lo, hi


def percentile(values: Sequence[float], p: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(p / 100 * (len(ordered) - 1))))
    return ordered[idx]


def paired_test(
    a: Sequence[float], b: Sequence[float], resamples: int = 10000, seed: int = 0
) -> tuple[float, float, float, float]:
    """Compare two methods on the same queries.

    Returns the mean difference ``a - b``, its 95% bootstrap interval and a two-sided p-value
    from a sign-flip permutation test (under no difference, each query's difference is equally
    likely to be positive or negative)."""
    if len(a) != len(b) or not a:
        raise ValueError("paired samples must be non-empty and the same length")
    diffs = [x - y for x, y in zip(a, b, strict=True)]
    n = len(diffs)
    observed = sum(diffs) / n
    lo, hi = bootstrap_ci(diffs, resamples=min(resamples, 2000), seed=seed)
    rng = random.Random(seed)
    nonzero = [d for d in diffs if d]
    if not nonzero:
        return observed, lo, hi, 1.0
    extreme = 0
    for _ in range(resamples):
        total = sum(d if rng.random() < 0.5 else -d for d in nonzero)
        if abs(total / n) >= abs(observed) - 1e-12:
            extreme += 1
    return observed, lo, hi, (extreme + 1) / (resamples + 1)
