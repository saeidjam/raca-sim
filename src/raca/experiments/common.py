"""Shared helpers: summary statistics, row building, progress reporting."""
from __future__ import annotations

import sys
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple


def mean_sd(xs: Iterable[float]) -> Tuple[float, float]:
    """Mean and sample standard deviation, ignoring NaN values."""
    xs = [x for x in xs if x == x]
    if not xs:
        return float("nan"), float("nan")
    m = sum(xs) / len(xs)
    return m, (sum((x - m) ** 2 for x in xs) / max(len(xs) - 1, 1)) ** 0.5


def ci95(xs: Sequence[float]) -> Tuple[float, float]:
    """Normal-approximation 95 % confidence interval of the mean (t, n-1)."""
    from statistics import NormalDist  # stdlib
    xs = [x for x in xs if x == x]
    n = len(xs)
    if n < 2:
        return float("nan"), float("nan")
    m, sd = mean_sd(xs)
    # Student t quantiles for small n (two-sided 95 %)
    t_tab = {2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571, 7: 2.447, 8: 2.365,
             9: 2.306, 10: 2.262, 11: 2.228, 12: 2.201, 15: 2.145, 20: 2.093, 30: 2.045}
    q = t_tab.get(n, NormalDist().inv_cdf(0.975))
    h = q * sd / n ** 0.5
    return m - h, m + h


def summarize(row: Dict, samples: Dict[str, List[float]], keys: Sequence[str]) -> Dict:
    """Add rounded mean and sd columns for ``keys`` to ``row`` (in order)."""
    for k in keys:
        m, sd = mean_sd(samples[k])
        row[k] = round(m, 2)
        row[k + "_sd"] = round(sd, 2)
    return row


Reporter = Callable[[str], None]


def stderr_reporter(quiet: bool = False) -> Reporter:
    def report(msg: str) -> None:
        if not quiet:
            print(msg, file=sys.stderr, flush=True)
    return report


def seeds_or_default(seeds: Optional[Sequence[int]], default: Sequence[int]) -> List[int]:
    return list(seeds) if seeds else list(default)
