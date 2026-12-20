"""E3: do the fusion rules matter? (Section VI-E of the article)

Simulated camera-radar fusion for emergency braking. Two assumptions about the
declared uncertainty of inpainted camera frames are reported: camera-like
(the frames look exactly like measurements) and inflated to 0.6 m.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Sequence

from raca.experiments import SEEDS
from raca.experiments.common import Reporter, seeds_or_default, stderr_reporter
from raca.sim import braking

SYN_SD = (("camera-like", None), ("inflated 0.6 m", 0.6))
METRICS = ("unsafe", "missed", "false_brakes")


def _mean_sd_strict(xs):
    # E3 uses the plain sample statistics (no NaN can occur); kept separate so
    # that the published e3.csv is reproduced exactly.
    mu = sum(xs) / len(xs)
    sd = (sum((x - mu) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5
    return mu, sd


def run(seeds: Optional[Sequence[int]] = None, report: Optional[Reporter] = None) -> List[Dict]:
    report = report or stderr_reporter()
    seeds = seeds_or_default(seeds, SEEDS)
    if len(seeds) < 2:
        raise ValueError("E3 needs at least two seeds for a standard deviation")
    rows: List[Dict] = []
    for syn_label, syn_sd in SYN_SD:
        for attack in (False, True):
            res = defaultdict(list)
            for s in seeds:
                g, cr, msgs = braking.generate(s, attack=attack, syn_sd=syn_sd)
                for kind in braking.FUSIONS:
                    for k, v in braking.run(g, cr, msgs, kind).items():
                        res[(kind, k)].append(v)
            for kind in braking.FUSIONS:
                row = {"inpainted_sd": syn_label,
                       "attack": "camera patch +3 m" if attack else "none", "fusion": kind}
                for k in METRICS:
                    mu, sd = _mean_sd_strict(res[(kind, k)])
                    row[k] = round(mu, 2)
                    row[k + "_sd"] = round(sd, 2)
                rows.append(row)
                report(f"E3 {syn_label:<15} {row['attack']:<18} {kind:<8} "
                       f"unsafe={row['unsafe']:>6.2f}%  missed={row['missed']:>6.2f}%")
    return rows
