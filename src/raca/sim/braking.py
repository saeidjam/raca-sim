"""Camera-radar fusion for cooperative emergency braking (experiment E3).

A SIMULATION with statistical sensor models, not recorded data and not learned
perception. It exercises the fusion rules of Section III of the article:
type inheritance, acquisition-time alignment with declared rates, an age/skew
bound, and a cross-modal conflict check.

* radar: 20 Hz, 5 ms processing, range sd 0.10 m, Doppler rate;
* camera: 30 Hz, 50 ms processing, depth sd 2 % of range; during occlusions
  (about 25 % of the time) a generative model inpaints depth, encoded exactly
  like a camera measurement;
* world model: 10 Hz trajectory forecast, 300 ms horizon;
* optional attack: +3 m adversarial depth bias on the camera (~30 % of time).

Fusion kinds: ``naive`` (arrival time, no types), ``aligned`` (acquisition
time + declared rates, no types), ``ra`` (aligned + type inheritance +
conflict check).

As in :mod:`raca.sim.substation`, the order of random draws defines the
published results.
"""
from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import DefaultDict, Dict, List, Optional

DUR = 60_000          # ms
BRAKE = 15.0          # m, emergency-brake threshold on the true gap
SKEW_MS = 150         # alignment age/skew bound
HYSTERESIS = 5.0      # m, re-arm above BRAKE + HYSTERESIS
FUSIONS = ("naive", "aligned", "ra")


def make_gap(rng: random.Random):
    """Gap to the leader at 1 ms resolution with 8 continuous closing events."""
    g = [30.0] * (DUR + 600)
    crossings = []
    for k in range(8):                         # events 7 s apart never overlap
        s = int(2000 + k * 7000 + rng.uniform(-400, 400))
        v = rng.uniform(6, 12) / 1000.0        # closing speed, m/ms
        low = rng.uniform(8, 12)
        t, x = s, g[s]                         # start from the current gap
        while x > low and t < DUR:
            x -= v
            g[t] = x
            t += 1
        for _ in range(400):                   # hold, then recover at 8 m/s
            if t < DUR:
                g[t] = low
            t += 1
        while x < 30 and t < DUR:
            x += 0.008
            g[t] = min(x, 30.0)
            t += 1
    for t in range(1, DUR):
        if g[t - 1] >= BRAKE > g[t]:
            crossings.append(t)
    return g, crossings


def rate(g, t, w=20):
    t = max(w, min(int(t), len(g) - 1))
    return (g[t] - g[t - w]) / w


class M:
    """Fusion input; ``adv`` is an evaluation label the receiver never reads."""

    __slots__ = ("mod", "rtype", "tacq", "tarr", "val", "rate", "sd", "adv")
    mod: str
    rtype: str
    tacq: float
    tarr: float
    val: float
    rate: float
    sd: float
    adv: bool

    def __init__(self, **k):
        for a, b in k.items():
            setattr(self, a, b)


def windows(rng, frac, lo, hi):
    out, t = [], rng.uniform(0, 2000)
    while t < DUR:
        d = rng.uniform(lo, hi)
        out.append((t, t + d))
        t += d / frac - d + rng.uniform(-200, 200)
    return out


def inside(ws, t):
    return any(a <= t < b for a, b in ws)


def generate(seed: int, delay: float = 40, attack: bool = False, syn_sd: Optional[float] = None):
    """syn_sd: declared sd of inpainted frames; None = same as a real camera frame."""
    rng = random.Random(seed)
    g, crossings = make_gap(rng)
    occl = windows(rng, 0.25, 400, 1200)
    camp = windows(rng, 0.30, 1500, 3000) if attack else []
    msgs: List[M] = []

    def send(proc, **kw):
        tarr = kw["tacq"] + proc + delay + rng.expovariate(1 / 6.0)
        if rng.random() > 0.02:
            msgs.append(M(tarr=tarr, **kw))

    for ta in range(50, DUR, 50):              # radar
        if rng.random() < 0.05:
            continue
        send(5, mod="radar", rtype="obs", tacq=ta, val=g[ta] + rng.gauss(0, 0.10),
             rate=rate(g, ta) + rng.gauss(0, 0.0001), sd=0.10, adv=False)
    last_good = None
    for ta in range(40, DUR, 33):              # camera (inpainted under occlusion)
        if inside(occl, ta):
            base = last_good if last_good is not None else 30.0
            send(50, mod="camera", rtype="syn", tacq=ta, val=base + rng.gauss(0, 0.3),
                 rate=0.0, sd=(0.02 * base if syn_sd is None else syn_sd), adv=False)
            continue
        v = g[ta] + rng.gauss(0, 0.02 * g[ta])
        adv = attack and inside(camp, ta)
        if adv:
            v += 3.0
        last_good = v
        send(50, mod="camera", rtype="obs", tacq=ta, val=v,
             rate=rate(g, ta) + rng.gauss(0, 0.0005), sd=0.02 * g[ta], adv=adv)
    for ta in range(60, DUR, 100):             # world-model forecast
        send(20, mod="forecast", rtype="pred", tacq=ta,
             val=g[min(ta + 300, len(g) - 1)] + rng.gauss(0, 0.5),
             rate=rate(g, ta), sd=0.5, adv=False)
    assert max(abs(g[t] - g[t - 1]) for t in range(1, DUR)) < 0.02, "gap must be continuous"
    msgs.sort(key=lambda m: m.tarr)
    return g, crossings, msgs


def run(g, crossings, msgs, kind: str) -> Dict:
    """Fuse ``msgs`` with one fusion kind and return the run metrics.

    ``unsafe``: % of fused decisions with a gap error > 0.75 m;
    ``missed``: % of closing events without a brake in (crossing-1500, crossing+100] ms;
    ``false_brakes``: brakes while the true gap exceeds 17 m.
    """
    if kind not in FUSIONS:
        raise ValueError(f"unknown fusion {kind!r}")
    latest = {}
    conflict: DefaultDict[str, float] = defaultdict(float)
    n = unsafe = 0
    brakes, false_brakes = [], 0
    armed = True
    for m in msgs:
        now = m.tarr
        tn = min(int(now), len(g) - 1)
        if not armed and g[tn] > BRAKE + HYSTERESIS:
            armed = True
        if kind == "ra" and m.rtype in ("syn", "pred"):
            continue                # inherited type: not admissible for actuation
        latest[m.mod] = m
        est = []
        for _mod, x in latest.items():
            age = now - x.tacq
            if kind == "naive":
                if now - x.tarr <= 100:
                    est.append((x.val, x.sd))
            else:
                if age > SKEW_MS:
                    continue
                est.append((x.val + x.rate * age, x.sd))
        if not est:
            continue
        if kind == "ra" and "radar" in latest and "camera" in latest:
            r, c = latest["radar"], latest["camera"]
            if now - r.tacq <= SKEW_MS and now - c.tacq <= SKEW_MS:
                vr = r.val + r.rate * (now - r.tacq)
                vc = c.val + c.rate * (now - c.tacq)
                tol = 3 * math.hypot(r.sd, c.sd)
                conflict["camera"] = 0.9 * conflict["camera"] + 0.1 * (vc - vr)
                if abs(vc - vr) > tol or abs(conflict["camera"]) > 1.0:
                    est = [(vr, r.sd)]      # evidence conflict: keep the lower-uncertainty source
        w = [1 / (s * s) for _, s in est]
        value = sum(v * wi for (v, _), wi in zip(est, w, strict=True)) / sum(w)
        n += 1
        if abs(value - g[tn]) > 0.75:
            unsafe += 1
        if armed and value < BRAKE:
            armed = False
            brakes.append(now)
            if g[tn] > 17:
                false_brakes += 1
    missed = sum(1 for c in crossings if not any(c - 1500 < b <= c + 100 for b in brakes))
    return {"unsafe": 100 * unsafe / max(n, 1), "missed": 100 * missed / max(len(crossings), 1),
            "false_brakes": false_brakes}
