"""E2: what does each defense contribute? (Fig. 3b of the article)

Removes one component of the full reality-aware receiver at a time, under
four attacks at 20 ms of added delay, ten seeds.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Dict, List, Optional, Sequence

from raca.experiments import SEEDS
from raca.experiments.common import Reporter, seeds_or_default, stderr_reporter, summarize
from raca.sim import receivers, substation, wire

ATTACKS = ("relabel", "bias8", "bias2.5", "ratefalse")
FULL = dict(receivers.RA_FULL)
VARIANTS = {
    "RA full": dict(FULL),
    "- type attestation": dict(FULL, types=False),
    "- use scope": dict(FULL, use=False),
    "- consistency": dict(FULL, cons=False, seqtest=False),
    "- sequential test": dict(FULL, seqtest=False),
    "- rate bound": dict(FULL, ratebound=False),
}
METRICS = ("harm", "unsafe", "avail", "missed")
DELAY_MS = 20


def run(seeds: Optional[Sequence[int]] = None, attacks: Sequence[str] = ATTACKS,
        use_wire: bool = True, report: Optional[Reporter] = None) -> List[Dict]:
    report = report or stderr_reporter()
    seeds = seeds_or_default(seeds, SEEDS)
    registry = wire.build_registry() if use_wire else None
    rows: List[Dict] = []
    for attack in attacks:
        res = defaultdict(list)
        for s in seeds:
            T, cr, msgs = substation.generate(s, DELAY_MS, attack)
            if registry is not None:
                msgs = wire.transmit(msgs, registry)
            for name, cfg in VARIANTS.items():
                for k, v in receivers.run(T, cr, msgs, cfg).items():
                    res[(name, k)].append(v)
        for name in VARIANTS:
            row = summarize({"attack": attack, "variant": name},
                            {k: res[(name, k)] for k in METRICS}, METRICS)
            rows.append(row)
            report(f"E2 {attack:<10} {name:<20} unsafe={row['unsafe']:>6.2f}%  "
                   f"harm={row['harm']:>6.2f}%  avail={row['avail']:>6.2f}%")
    return rows
