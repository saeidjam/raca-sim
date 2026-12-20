"""Pre-registered calibration of the sequential-test threshold.

Rule (fixed before the reported runs): the smallest threshold, in 0.1 degC
steps from 0.4 degC, that keeps honest-sensor quarantine below 1 % of their
messages on the pilot seeds (1-5), attack-free, at 20 ms of added delay.
The reported seeds (101-110) are never used here.
"""
from __future__ import annotations

from typing import Dict, Optional, Sequence

from raca.experiments import PILOT
from raca.experiments.common import Reporter, seeds_or_default, stderr_reporter
from raca.sim import receivers, substation

TARGET = 0.01
GRID = [round(0.4 + 0.1 * k, 1) for k in range(15)]


def quarantine_rate(thr: float, seeds: Sequence[int]) -> float:
    q = n = 0
    for sd in seeds:
        T, cr, msgs = substation.generate(sd, 20)
        flags: list = []
        receivers.run(T, cr, msgs, {"kind": "regr", "seqtest": True, "thr": thr}, trace=flags)
        for src, quarantined in flags:
            if src in substation.SENSORS:
                q += quarantined
                n += 1
    return q / n


def run(seeds: Optional[Sequence[int]] = None, report: Optional[Reporter] = None) -> Dict:
    report = report or stderr_reporter()
    seeds = seeds_or_default(seeds, PILOT)
    for thr in GRID:
        rate = quarantine_rate(thr, seeds)
        report(f"calibration thr={thr:.1f} degC  honest quarantine={100 * rate:.2f}%")
        if rate < TARGET:
            return {"threshold": thr, "honest_quarantine_pct": round(100 * rate, 3),
                    "pilot_seeds": list(seeds), "matches_default": thr == receivers.THR}
    return {"threshold": None, "pilot_seeds": list(seeds), "matches_default": False}
