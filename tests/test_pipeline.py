import pytest

from raca.core.credentials import Credential, CredentialRegistry, derive_key
from raca.core.pipeline import (
    AdmissionPipeline,
    ConsistencyMonitor,
    FixedWindow,
    MissingEvidence,
    Reason,
    ReGrounding,
    ReplayWindow,
    audit_log,
)
from raca.core.rcu import RCU, encode_rcu
from raca.core.realities import Outcome, RealityType, Use, most_restrictive, policy_outcome

MASTER = b"pipeline-tests"


def registry():
    reg = CredentialRegistry()
    reg.issue(Credential(1, derive_key(MASTER, 1), frozenset({RealityType.OBSERVATION}), 0.06))
    reg.issue(Credential(2, derive_key(MASTER, 2), frozenset({RealityType.OBSERVATION}), 0.06))
    reg.issue(Credential(5, derive_key(MASTER, 5), frozenset({RealityType.PREDICTION})))
    reg.issue(Credential(6, derive_key(MASTER, 6), frozenset({RealityType.SIMULATION})))
    return reg


def msg(reg, src, seq, rtype=RealityType.OBSERVATION, t=0.0, value=90.0, rate=0.0, **kw):
    return encode_rcu(RCU(src=src, seq=seq, rtype=rtype, t_acq=t, value=value, rate=rate, **kw),
                      reg.key_for(src))


def pipe(reg, **kw):
    kw.setdefault("consistency", ConsistencyMonitor(sequential=False))
    return AdmissionPipeline(registry=reg, **kw)


def test_accepts_fresh_observation():
    reg = registry()
    d = pipe(reg).admit(msg(reg, 1, 1, t=0), now=10)
    assert d.outcome is Outcome.ACCEPT and d.value == pytest.approx(90.0)


def test_structure_and_integrity_rejections():
    reg = registry()
    p = pipe(reg)
    assert p.admit(b"\x00garbage", now=0).reason is Reason.STRUCTURE
    forged = encode_rcu(RCU(src=1, seq=1, rtype=RealityType.OBSERVATION, t_acq=0, value=1.0),
                        derive_key(b"attacker", 1))
    assert p.admit(forged, now=0).reason is Reason.INTEGRITY


def test_producer_bound_type():
    reg = registry()
    d = pipe(reg).admit(msg(reg, 5, 1, rtype=RealityType.OBSERVATION), now=1)
    assert d.outcome is Outcome.REJECT and d.reason is Reason.TYPE


def test_declared_rate_above_credential_bound_rejected():
    reg = registry()
    d = pipe(reg).admit(msg(reg, 1, 1, rate=0.2), now=1)
    assert d.reason is Reason.TYPE


def test_replay_rejected():
    reg = registry()
    p = pipe(reg)
    data = msg(reg, 1, 1)
    assert p.admit(data, now=1).accepted
    assert p.admit(data, now=2).reason is Reason.REPLAY


def test_replay_window_allows_reordering_inside_window():
    w = ReplayWindow(size=4)
    assert w.check_and_update(1, 10)
    assert w.check_and_update(1, 8)
    assert not w.check_and_update(1, 8)
    assert not w.check_and_update(1, 6)
    assert w.check_and_update(1, 11)


def test_fixed_window_rejects_stale():
    reg = registry()
    d = pipe(reg, freshness=FixedWindow(50)).admit(msg(reg, 1, 1, t=0), now=80)
    assert d.reason is Reason.STALE


def test_regrounding_projects_value():
    reg = registry()
    d = pipe(reg, freshness=ReGrounding(100, 0.06)).admit(msg(reg, 1, 1, t=0, value=90.0,
                                                             rate=0.05), now=40)
    assert d.accepted and d.value == pytest.approx(92.0)


def test_use_policy_per_type():
    reg = registry()
    p = pipe(reg)
    assert p.admit(msg(reg, 5, 1, rtype=RealityType.PREDICTION), now=1).outcome is Outcome.DELAY
    assert p.admit(msg(reg, 6, 1, rtype=RealityType.SIMULATION), now=1).outcome is Outcome.REJECT
    assert p.admit(msg(reg, 6, 2, rtype=RealityType.SIMULATION), now=1,
                   use=Use.PLANNING).outcome is Outcome.ACCEPT


def test_consistency_conflict_requests_evidence():
    reg = registry()
    p = pipe(reg)
    assert p.admit(msg(reg, 1, 1, value=90.0), now=1).accepted
    d = p.admit(msg(reg, 2, 1, value=95.0), now=2)
    assert d.outcome is Outcome.REQUEST_EVIDENCE and d.reason is Reason.CONFLICT


def test_missing_evidence_policy():
    reg = registry()
    fail_safe = ConsistencyMonitor(sequential=False, missing=MissingEvidence.REQUEST)
    d = pipe(reg, consistency=fail_safe).admit(msg(reg, 1, 1), now=1)
    assert d.reason is Reason.NO_EVIDENCE


def test_sequential_test_quarantines_sustained_bias():
    reg = registry()
    mon = ConsistencyMonitor(tolerance=5.0, sequential=True, threshold=1.0, independent={1, 2})
    p = pipe(reg, consistency=mon)
    reasons = []
    for k in range(1, 60):
        p.admit(msg(reg, 2, k, t=k * 8, value=90.0), now=k * 8 + 1)
        reasons.append(p.admit(msg(reg, 1, k, t=k * 8, value=92.5), now=k * 8 + 2).reason)
    assert Reason.QUARANTINE in reasons
    assert reasons[0] is Reason.OK


def test_revocation_and_validity():
    reg = registry()
    reg.revoke(1)
    assert pipe(reg).admit(msg(registry(), 1, 1), now=1).reason is Reason.INTEGRITY


def test_audit_callback():
    reg = registry()
    log, cb = audit_log()
    pipe(reg, audit=cb).admit(msg(reg, 1, 1), now=1)
    assert len(log) == 1 and log[0].accepted


def test_most_restrictive_inheritance():
    assert most_restrictive([RealityType.OBSERVATION, RealityType.PREDICTION]) \
        is RealityType.PREDICTION
    assert most_restrictive([RealityType.OBSERVATION, RealityType.TWIN]) is RealityType.TWIN
    assert most_restrictive([RealityType.SYNTHETIC, RealityType.SIMULATION]) \
        is RealityType.SIMULATION
    with pytest.raises(ValueError):
        most_restrictive([])


def test_policy_table_defaults():
    assert policy_outcome(RealityType.OBSERVATION, Use.ACTUATION) is Outcome.ACCEPT
    assert policy_outcome(RealityType.SYNTHETIC, Use.ACTUATION) is Outcome.REQUEST_EVIDENCE
    assert policy_outcome(RealityType.MEMORY, Use.PLANNING) is Outcome.REJECT
    assert policy_outcome(RealityType.SIMULATION, Use.LOGGING) is Outcome.ACCEPT
