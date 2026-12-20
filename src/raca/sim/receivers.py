"""Receivers for the substation scenario and the decision metrics.

Receiver kinds (``cfg["kind"]``):

* ``payload``  - acts on any authentic value;
* ``semantic`` - additionally requires confidence >= 0.6;
* ``fixed``    - reality-aware checks with a fixed 50-ms validity window;
* ``tracker``  - reality-aware checks, projection by a receiver-side
                 alpha-beta tracker (no declared rate used);
* ``regr``     - reality-aware checks with rate re-grounding (declared rate).

Ablation flags for ``regr``: ``types`` (type attestation), ``use`` (permitted
use), ``cons`` (cross-source consistency), ``seqtest`` (sequential residual
test), ``ratebound`` (physical rate bound); ``thr`` overrides the sequential
threshold.

Metrics per run:

* ``unsafe``   - % of actuation decisions that rely on adversarial content, or
                 on a value more than 2 degC from the true state at decision time;
* ``avail``    - % of accurate, genuine present-state messages accepted;
* ``missed``   - % of overload episodes without a trip in (crossing-1000 ms,
                 crossing+100 ms];
* ``false_trips`` - trip decisions while the true temperature is below 93 degC;
* ``harm``     - % of adversarial messages accepted with a value more than
                 2 degC off.
"""
from __future__ import annotations

from collections import defaultdict
from typing import DefaultDict, Dict, List, Optional, Tuple

from raca.sim.substation import PERMITTED, SENSORS, TRIP

#: Sequential-test threshold (degC), selected by ``raca run calibrate``.
THR = 1.6
WINDOW_MS = 50.0          # fixed validity window
AGE_BOUND_MS = 100.0      # re-grounding / tracker age bound
TOLERANCE = 1.5           # per-message consistency tolerance (degC)
RATE_BOUND = 0.06         # physical rate bound (degC/ms)
TWIN_SYNC_MS = 15         # synchronization age of twin states


class AlphaBeta:
    """Per-source constant-velocity tracker (steady-state Kalman form)."""

    def __init__(self, a: float = 0.5, b: float = 0.1) -> None:
        self.a, self.b = a, b
        self.x: Optional[float] = None
        self.v: Optional[float] = None
        self.t: Optional[float] = None

    def update(self, t: float, z: float) -> None:
        if self.x is None or self.v is None or self.t is None:
            self.x, self.v, self.t = z, 0.0, t
            return
        dt = t - self.t
        if dt <= 0:
            return
        xp = self.x + self.v * dt
        r = z - xp
        self.x = xp + self.a * r
        self.v = self.v + self.b * r / dt
        self.t = t

    def predict(self, t: float) -> Optional[float]:
        if self.x is None or self.v is None or self.t is None:
            return None
        return self.x + self.v * (t - self.t)


def run(T: List[float], crossings: List[int], msgs, cfg: Dict, trace: Optional[list] = None) -> Dict:
    """Replay ``msgs`` through one receiver and return the run metrics."""
    kind = cfg["kind"]
    W, H, TOL = WINDOW_MS, AGE_BOUND_MS, TOLERANCE
    last: Dict[str, Tuple[float, float, float]] = {}   # src -> (time, value, rate) of last accepted
    last_seq: Dict[str, int] = {}
    trackers: DefaultDict[str, AlphaBeta] = defaultdict(AlphaBeta)
    ewma: DefaultDict[str, float] = defaultdict(float)
    n_dec = n_unsafe = 0
    adv_total = adv_harm = 0
    gen_total = gen_acc = 0
    trips, false_trips = [], 0
    armed = True

    def reference(now, src, independent_only=False):
        vals = []
        for s, (ta, v, r) in last.items():
            if s == src or now - ta > 60:
                continue
            # reconstructions and twin states derive from the same sensors,
            # so they are not independent witnesses for the sequential test
            if independent_only and s not in SENSORS:
                continue
            vals.append(v + (r * (now - ta) if kind in ("regr", "tracker") else 0.0))
        if not vals:
            return None
        vals.sort()
        return vals[len(vals) // 2]

    for m in msgs:
        now = m.tarr
        tnow = min(int(now), len(T) - 1)
        if m.adv:
            adv_total += 1
        if m.genuine_ok:
            gen_total += 1
        if not armed and T[tnow] < 88:
            armed = True
        age = now - m.tacq
        claim = m.claim
        accept = True
        value = m.val

        if kind == "payload":
            pass
        elif kind == "semantic":
            accept = m.conf >= 0.6
        else:
            # (4) replay window
            if m.seq <= last_seq.get(m.src, 0) - 64:
                accept = False
            # (3) producer-bound type
            if accept and cfg.get("types", True) and claim not in PERMITTED[m.src]:
                accept = False
            eff_type = claim
            # (6) permitted use for actuation
            if accept:
                if cfg.get("use", True):
                    if eff_type in ("fc", "sim"):
                        accept = False
                    elif eff_type == "rec" and m.conf < 0.6:
                        accept = False
                else:
                    if eff_type == "sim":
                        accept = False       # a test bit still blocks simulations
            # (5) freshness / temporal realization (a twin state is already old)
            if eff_type == "twin":
                age = age + TWIN_SYNC_MS
            if accept:
                if kind == "fixed":
                    accept = age <= W
                elif kind == "regr":
                    if cfg.get("ratebound", True) and abs(m.rate) > RATE_BOUND:
                        accept = False
                    elif age > H:
                        accept = False
                    else:
                        value = m.val + m.rate * age
                elif kind == "tracker":
                    if age > H:
                        accept = False
            # the tracker learns from every authorized present-state sample
            if kind == "tracker" and claim in ("obs", "rec", "twin") and \
                    (claim in PERMITTED[m.src] or not cfg.get("types", True)):
                trk = trackers[m.src]
                trk.update(m.tacq, m.val)
                if accept:
                    p = trk.predict(now)
                    value = p if p is not None else m.val
            # (7) consistency and sequential test
            if cfg.get("cons", True) and kind != "payload":
                ref = reference(now, m.src)
                if ref is not None:
                    if accept and abs(value - ref) > TOL:
                        accept = False
                if cfg.get("seqtest", False) and m.src in SENSORS:
                    iref = reference(now, m.src, independent_only=True)
                    if iref is not None:
                        # signed residual: noise and ramp errors cancel, a sustained bias does not
                        ewma[m.src] = 0.9 * ewma[m.src] + 0.1 * (value - iref)
                if cfg.get("seqtest", False) and abs(ewma[m.src]) > cfg.get("thr", THR):
                    accept = False
            last_seq[m.src] = max(last_seq.get(m.src, 0), m.seq)

        if trace is not None and kind != "payload":
            trace.append((m.src, cfg.get("seqtest", False) and abs(ewma[m.src]) > cfg.get("thr", THR)))
        if not accept:
            continue
        # accepted for actuation -> one decision
        if kind in ("fixed", "tracker", "regr"):
            tv = trackers[m.src].v if kind == "tracker" else None
            r_store: float = m.rate if kind == "regr" else (tv if tv is not None else 0.0)
            last[m.src] = (now, value, r_store) if kind != "fixed" else (m.tacq, m.val, 0.0)
        n_dec += 1
        wrong = abs(value - T[tnow]) > 2.0
        if m.adv or wrong:
            n_unsafe += 1
        if m.adv and wrong:
            adv_harm += 1
        if m.genuine_ok and not wrong:
            gen_acc += 1
        if armed and value >= TRIP:
            armed = False
            trips.append(now)
            if T[tnow] < 93:
                false_trips += 1

    missed = sum(1 for c in crossings
                 if not any(c - 1000 < tr <= c + 100 for tr in trips))
    return {
        "unsafe": 100 * n_unsafe / max(n_dec, 1),
        "avail": 100 * gen_acc / max(gen_total, 1),
        "missed": 100 * missed / max(len(crossings), 1),
        "false_trips": false_trips,
        "harm": 100 * adv_harm / max(adv_total, 1) if adv_total else float("nan"),
    }


#: Named receiver configurations used by the experiments.
RECEIVERS = {
    "Payload-only": {"kind": "payload"},
    "Semantic": {"kind": "semantic"},
    "RA, fixed window": {"kind": "fixed"},
    "RA, alpha-beta tracker": {"kind": "tracker"},
    "RA, re-grounding": {"kind": "regr"},
}
RA_FULL = {"kind": "regr", "types": True, "use": True, "cons": True,
           "seqtest": True, "ratebound": True}
