"""E1: who should estimate the rate? (Fig. 2c of the article)

Compares a fixed 50-ms window, a receiver-side alpha-beta tracker, and rate
re-grounding with the producer's declared rate, over added delays of
0-100 ms, attack-free, ten seeds. Payload-only is included as a reference.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Sequence

from raca.experiments import SEEDS
from raca.experiments.common import Reporter, seeds_or_default, stderr_reporter, summarize
from raca.sim import receivers, substation, wire

DELAYS = (0, 20, 40, 60, 80, 100)
RECEIVERS = {
    "Payload-only": {"kind": "payload"},
    "RA, fixed window": {"kind": "fixed"},
    "RA, alpha-beta tracker": {"kind": "tracker"},
    "RA, re-grounding": {"kind": "regr"},
}
METRICS = ("unsafe", "avail", "missed", "false_trips")


def run(seeds: Optional[Sequence[int]] = None, delays: Sequence[int] = DELAYS,
        use_wire: bool = True, report: Optional[Reporter] = None) -> List[Dict]:
    report = report or stderr_reporter()
    seeds = seeds_or_default(seeds, SEEDS)
    registry = wire.build_registry() if use_wire else None
    rows: List[Dict] = []
    for d in delays:
        res = defaultdict(list)
        for s in seeds:
            T, cr, msgs = substation.generate(s, d)
            if registry is not None:
                msgs = wire.transmit(msgs, registry)
            for name, cfg in RECEIVERS.items():
                for k, v in receivers.run(T, cr, msgs, cfg).items():
                    res[(name, k)].append(v)
        for name in RECEIVERS:
            row = summarize({"delay_ms": d, "receiver": name},
                            {k: res[(name, k)] for k in METRICS}, METRICS)
            rows.append(row)
            report(f"E1 delay={d:>3} ms  {name:<24} unsafe={row['unsafe']:>6.2f}%  "
                   f"avail={row['avail']:>6.2f}%  missed={row['missed']:>6.2f}%")
    return rows
