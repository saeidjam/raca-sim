"""Generic seven-check admission pipeline for RCUs (Section V of the article).

Checks run in increasing order of cost and stop at the first failure:

1. structure          (malformed bytes)              -> REJECT
2. integrity          (unknown key, bad tag)         -> REJECT
3. type attestation   (type not in credential)       -> REJECT
4. replay             (sequence outside window)      -> REJECT
5. freshness          (age / rate bound)             -> REJECT
6. permitted use      (type vs. requested use)       -> policy outcome
7. evidential consistency (vs. other sources)        -> REQUEST_EVIDENCE

The pipeline is a reference for the protocol logic and is exercised by the
unit tests and ``raca demo``. The companion experiments use the specialised,
vectorisable receivers in :mod:`raca.sim.receivers`, which implement the same
checks for the scalar scenarios.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional, Set, Tuple

from raca.core.credentials import CredentialRegistry
from raca.core.rcu import RCU, IntegrityError, StructureError, decode_rcu
from raca.core.realities import DEFAULT_ACTUATION_POLICY, Outcome, RealityType, Use, policy_outcome

__all__ = ["Reason", "Decision", "ReplayWindow", "FreshnessPolicy", "FixedWindow",
           "ReGrounding", "ConsistencyMonitor", "MissingEvidence", "AdmissionPipeline"]


class Reason(str, Enum):
    OK = "ok"
    STRUCTURE = "structure"
    INTEGRITY = "integrity"
    TYPE = "type-not-permitted"
    REPLAY = "replay"
    STALE = "stale"
    RATE_BOUND = "rate-out-of-bound"
    USE = "use-not-permitted"
    CONFLICT = "evidence-conflict"
    QUARANTINE = "source-quarantined"
    NO_EVIDENCE = "no-independent-evidence"


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    reason: Reason
    rcu: Optional[RCU] = None
    value: Optional[float] = None       # value at decision time (re-grounded if applicable)

    @property
    def accepted(self) -> bool:
        return self.outcome is Outcome.ACCEPT


class ReplayWindow:
    """Per-source sliding window over sequence numbers (IPsec-style)."""

    def __init__(self, size: int = 64) -> None:
        self.size = size
        self._top: Dict[int, int] = {}
        self._seen: Dict[int, Set[int]] = {}

    def check_and_update(self, src: int, seq: int) -> bool:
        top = self._top.get(src)
        seen = self._seen.setdefault(src, set())
        if top is None:
            self._top[src] = seq
            seen.add(seq)
            return True
        if seq <= top - self.size or seq in seen:
            return False
        seen.add(seq)
        if seq > top:
            self._top[src] = seq
            low = seq - self.size
            self._seen[src] = {s for s in seen if s > low}
        return True


class FreshnessPolicy:
    """Temporal admissibility: returns (admissible, value at decision time)."""

    def evaluate(self, rcu: RCU, now: float) -> Tuple[bool, Optional[float], Reason]:
        raise NotImplementedError


@dataclass
class FixedWindow(FreshnessPolicy):
    window_ms: float = 50.0

    def evaluate(self, rcu, now):
        age = now - rcu.t_acq + (rcu.sync_age_ms or 0.0)
        if age > self.window_ms:
            return False, None, Reason.STALE
        return True, float(rcu.value), Reason.OK


@dataclass
class ReGrounding(FreshnessPolicy):
    """Project the value to decision time with the declared rate.

    ``age_bound_ms`` limits the projection; ``rate_bound`` (if set) rejects
    declared rates outside a physical bound of the process.
    """

    age_bound_ms: float = 100.0
    rate_bound: Optional[float] = 0.06

    def evaluate(self, rcu, now):
        age = now - rcu.t_acq + (rcu.sync_age_ms or 0.0)
        if self.rate_bound is not None and rcu.rate is not None and abs(rcu.rate) > self.rate_bound:
            return False, None, Reason.RATE_BOUND
        if age > self.age_bound_ms:
            return False, None, Reason.STALE
        rate = rcu.rate or 0.0
        return True, float(rcu.value) + rate * age, Reason.OK


class MissingEvidence(str, Enum):
    """Fallback when no independent reference is available (check 7)."""

    ACCEPT = "accept"                 # fail-operational (the prototype's behaviour)
    REQUEST = "request-evidence"      # fail-safe


@dataclass
class ConsistencyMonitor:
    """Cross-source consistency with an optional sequential (EWMA) test.

    ``independent`` lists sources that count as independent witnesses for the
    sequential test; derived sources (twins, reconstructions) should not.
    """

    tolerance: float = 1.5
    max_ref_age_ms: float = 60.0
    sequential: bool = True
    weight: float = 0.1
    threshold: float = 1.6
    independent: Optional[Set[int]] = None
    missing: MissingEvidence = MissingEvidence.ACCEPT
    _last: Dict[int, Tuple[float, float, float]] = field(default_factory=dict)
    _ewma: Dict[int, float] = field(default_factory=dict)

    def _reference(self, now: float, src: int, independent_only: bool) -> Optional[float]:
        vals = []
        for s, (t, v, r) in self._last.items():
            if s == src or now - t > self.max_ref_age_ms:
                continue
            if independent_only and self.independent is not None and s not in self.independent:
                continue
            vals.append(v + r * (now - t))
        if not vals:
            return None
        vals.sort()
        return vals[len(vals) // 2]

    def quarantined(self, src: int) -> bool:
        return self.sequential and abs(self._ewma.get(src, 0.0)) > self.threshold

    def evaluate(self, src: int, value: float, now: float) -> Reason:
        ref = self._reference(now, src, independent_only=False)
        if self.sequential and (self.independent is None or src in self.independent):
            iref = self._reference(now, src, independent_only=True)
            if iref is not None:
                prev = self._ewma.get(src, 0.0)
                self._ewma[src] = (1 - self.weight) * prev + self.weight * (value - iref)
        if self.quarantined(src):
            return Reason.QUARANTINE
        if ref is None:
            return Reason.OK if self.missing is MissingEvidence.ACCEPT else Reason.NO_EVIDENCE
        return Reason.OK if abs(value - ref) <= self.tolerance else Reason.CONFLICT

    def record(self, src: int, value: float, now: float, rate: float = 0.0) -> None:
        self._last[src] = (now, value, rate)


@dataclass
class AdmissionPipeline:
    registry: CredentialRegistry
    freshness: FreshnessPolicy = field(default_factory=ReGrounding)
    consistency: Optional[ConsistencyMonitor] = field(default_factory=ConsistencyMonitor)
    replay: ReplayWindow = field(default_factory=ReplayWindow)
    policy: Dict[RealityType, Outcome] = field(default_factory=lambda: dict(DEFAULT_ACTUATION_POLICY))
    audit: Optional[Callable[[Decision], None]] = None

    def _done(self, d: Decision) -> Decision:
        if self.audit is not None:
            self.audit(d)
        return d

    def admit(self, data: bytes, now: float, use: Use = Use.ACTUATION) -> Decision:
        # 1-2: structure and integrity
        try:
            rcu = decode_rcu(data, self.registry.key_for)
        except StructureError:
            return self._done(Decision(Outcome.REJECT, Reason.STRUCTURE))
        except IntegrityError:
            return self._done(Decision(Outcome.REJECT, Reason.INTEGRITY))
        cred = self.registry.get(rcu.src, now)
        # 3: producer-bound type
        if cred is None or not cred.permits(rcu.rtype) or not cred.rate_ok(rcu.rate):
            return self._done(Decision(Outcome.REJECT, Reason.TYPE, rcu))
        # 4: replay
        if not self.replay.check_and_update(rcu.src, rcu.seq):
            return self._done(Decision(Outcome.REJECT, Reason.REPLAY, rcu))
        # 5: freshness
        ok, value, why = self.freshness.evaluate(rcu, now)
        if not ok:
            return self._done(Decision(Outcome.REJECT, why, rcu))
        # 6: permitted use
        outcome = policy_outcome(rcu.rtype, use, self.policy)
        if outcome is not Outcome.ACCEPT:
            return self._done(Decision(outcome, Reason.USE, rcu))
        # 7: evidential consistency (actuation only)
        if use is Use.ACTUATION and self.consistency is not None and value is not None:
            why = self.consistency.evaluate(rcu.src, value, now)
            if why is not Reason.OK:
                return self._done(Decision(Outcome.REQUEST_EVIDENCE, why, rcu, value))
            self.consistency.record(rcu.src, value, now, rcu.rate or 0.0)
        return self._done(Decision(Outcome.ACCEPT, Reason.OK, rcu, value))


def audit_log() -> Tuple[List[Decision], Callable[[Decision], None]]:
    """Convenience helper: returns a list and a callback that appends to it."""
    log: List[Decision] = []
    return log, log.append
