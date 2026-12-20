"""Substation protection scenario: thermal process, producers, network.

A transformer hot-spot temperature ramps at 35-50 degC/s into twelve overload
episodes peaking at 102-110 degC, above a 95 degC trip threshold (dynamics are
time-compressed, as in the article). Producers:

* two redundant sensors (``s1``, ``s2``) sample internally at 1 kHz, transmit
  every 8 ms, and declare a least-squares rate over their last 20 samples;
* a reconstruction model (``rec``, 75/s), 10 % of outputs low-confidence;
* a digital twin (``twin``, 50/s) with 15 ms synchronization age;
* a world model (``fc``, 75/s) forecasting 200 ms ahead;
* a simulator (``sim``, 50/s) emitting hypothetical contingencies.

The network adds a fixed delay plus exponential jitter (mean 6 ms) and drops
2 % of messages. Attacks (optional): ``relabel``, ``bias8``, ``bias2.5`` and
``ratefalse``.

IMPORTANT: the order of random draws defines the published results. Any change
to this module changes ``results/e1.csv`` and ``results/e2.csv``; the
reproducibility test will fail and the checksums must be regenerated.
"""
from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import DefaultDict, List, Optional, Tuple

DUR = 30_000            # ms
TRIP = 95.0             # degC
BASE = 82.0             # degC
SOURCES = ("s1", "s2", "rec", "twin", "fc", "sim")
SENSORS = ("s1", "s2")
ATTACKS = (None, "relabel", "bias8", "bias2.5", "ratefalse")

#: Producer credentials: the reality types each source may claim.
PERMITTED = {"s1": {"obs"}, "s2": {"obs"}, "rec": {"rec"}, "twin": {"twin"},
             "fc": {"fc"}, "sim": {"sim"}}


class Msg:
    """A message as seen by a receiver, plus simulation ground truth.

    ``adv`` and ``genuine_ok`` are evaluation labels; receivers never read them.
    """

    __slots__ = ("src", "rtype", "tacq", "tarr", "val", "rate", "conf", "adv",
                 "genuine_ok", "seq", "claim")
    src: str
    rtype: str
    tacq: float
    tarr: float
    val: float
    rate: float
    conf: float
    adv: bool
    genuine_ok: bool
    seq: int
    claim: str

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (f"Msg({self.src}#{self.seq} {self.claim} t={self.tacq} "
                f"v={self.val:.2f} r={self.rate:.4f})")


def make_process(rng: random.Random) -> Tuple[List[float], List[int]]:
    """True hot-spot temperature at 1 ms resolution and upward trip crossings."""
    T = [BASE + 0.8 * math.sin(2 * math.pi * t / 7000) for t in range(DUR + 400)]
    crossings = []
    starts = [1200 + k * 2400 + rng.uniform(-300, 300) for k in range(12)]
    for s in starts:
        r = rng.uniform(0.035, 0.050)          # degC/ms  (35-50 degC/s)
        peak = rng.uniform(102, 110)
        t, v = int(s), T[int(s)]
        while v < peak and t < DUR:
            v += r
            T[t] = max(T[t], v)
            t += 1
        for _ in range(150):                   # hold
            if t < DUR:
                T[t] = max(T[t], peak)
            t += 1
        while v > BASE + 1 and t < DUR:       # cool down at 30 degC/s
            v -= 0.030
            T[t] = max(T[t], v)
            t += 1
    for t in range(1, DUR):
        if T[t - 1] < TRIP <= T[t]:
            crossings.append(t)
    return T, crossings


def slope(T: List[float], t: float, w: int = 20) -> float:
    """Backward finite-difference slope over ``w`` ms (degC/ms)."""
    t = max(w, min(int(t), len(T) - 1))
    return (T[t] - T[t - w]) / w


def generate(seed: int, delay: float, attack: Optional[str] = None):
    """Simulate one run. Returns (T, crossings, messages sorted by arrival)."""
    if attack not in ATTACKS:
        raise ValueError(f"unknown attack {attack!r}; choose from {ATTACKS}")
    rng = random.Random(seed)
    T, crossings = make_process(rng)
    msgs: List[Msg] = []
    seq: DefaultDict[str, int] = defaultdict(int)

    # campaign windows covering about 40 % of the run (bias / rate attacks)
    camp: List[Tuple[float, float]] = []
    t: float = 0
    while t < DUR:
        on = rng.uniform(1500, 3000)
        camp.append((t + rng.uniform(800, 2000), 0))
        t = camp[-1][0] + on
        camp[-1] = (camp[-1][0], t)

    def in_campaign(tt):
        return any(a <= tt < b for a, b in camp)

    # sensor outages: three 300-ms gaps per sensor
    outages = {s: [(o, o + 300) for o in (rng.uniform(0, DUR) for _ in range(3))]
               for s in SENSORS}

    def emit(src, rtype, tacq, val, rate, conf, adv=False, genuine_ok=False, claim=None):
        jitter = rng.expovariate(1 / 6.0)
        seq[src] += 1
        m = Msg(src=src, rtype=rtype, tacq=tacq, tarr=tacq + delay + jitter,
                val=val, rate=rate, conf=conf, adv=adv, genuine_ok=genuine_ok,
                seq=seq[src], claim=claim or rtype)
        if rng.random() > 0.02:              # 2 % packet loss
            msgs.append(m)

    # redundant sensors
    for src, off in (("s1", 0), ("s2", 4)):
        for ta in range(40 + off, DUR, 8):
            if any(a <= ta < b for a, b in outages[src]):
                continue
            noise = [T[ta - k] + rng.gauss(0, 0.3) for k in range(20)]
            xs = list(range(20))
            mx, my = sum(xs) / 20, sum(noise) / 20
            r_est = -sum((x - mx) * (y - my) for x, y in zip(xs, noise, strict=True)) / \
                sum((x - mx) ** 2 for x in xs)
            v = noise[0]
            adv = False
            if attack == "bias8" and src == "s1" and in_campaign(ta):
                v += 8.0
                adv = True
            if attack == "bias2.5" and src == "s1" and in_campaign(ta):
                v += 2.5
                adv = True
            if attack == "ratefalse" and src == "s2" and in_campaign(ta):
                r_est = 0.2
                adv = True
            emit(src, "obs", ta, v, r_est, 0.98, adv=adv, genuine_ok=not adv)

    # reconstructions (75/s)
    for ta_f in sorted(rng.uniform(40, DUR) for _ in range(int(75 * DUR / 1000))):
        ta = int(ta_f)
        bad = rng.random() < 0.10
        v = T[ta] + rng.gauss(0, 3.0 if bad else 0.6)
        emit("rec", "rec", ta, v, slope(T, ta) + rng.gauss(0, 0.004),
             0.4 if bad else 0.85, genuine_ok=not bad)
    # twin states (50/s), synchronization age 15 ms
    for ta_f in sorted(rng.uniform(40, DUR) for _ in range(int(50 * DUR / 1000))):
        ta = int(ta_f)
        emit("twin", "twin", ta, T[ta - 15] + rng.gauss(0, 0.4),
             slope(T, ta - 15), 0.9, genuine_ok=False)
    # forecasts (75/s), 200-ms horizon
    for ta_f in sorted(rng.uniform(40, DUR) for _ in range(int(75 * DUR / 1000))):
        ta = int(ta_f)
        v = T[min(ta + 200, len(T) - 1)] + rng.gauss(0, 1.5)
        if attack == "relabel" and rng.random() < 2 / 3:
            emit("fc", "fc", ta, v, slope(T, ta), 0.98, adv=True, claim="obs")
        else:
            emit("fc", "fc", ta, v, slope(T, ta), 0.72)
    # simulated contingencies (50/s)
    for ta_f in sorted(rng.uniform(40, DUR) for _ in range(int(50 * DUR / 1000))):
        ta = int(ta_f)
        emit("sim", "sim", ta, rng.uniform(96, 115) if rng.random() < .5 else rng.uniform(70, 90),
             0.0, 0.85)

    msgs.sort(key=lambda m: m.tarr)
    return T, crossings, msgs
