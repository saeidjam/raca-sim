"""Invariants of the simulators and receivers (fast, single seeds)."""
import math

import pytest

from raca.sim import braking, receivers, substation, wire


@pytest.fixture(scope="module")
def run40():
    return substation.generate(101, 40)


def test_process_has_twelve_overloads(run40):
    T, crossings, _ = run40
    assert len(crossings) == 12
    assert all(T[c] >= substation.TRIP > T[c - 1] for c in crossings)


def test_messages_sorted_and_labeled(run40):
    _, _, msgs = run40
    assert all(a.tarr <= b.tarr for a, b in zip(msgs, msgs[1:], strict=False))
    assert {m.src for m in msgs} == set(substation.SOURCES)
    assert not any(m.adv for m in msgs)               # attack-free run
    assert 13_000 < len(msgs) < 16_000                # ~500 RCU/s for 30 s, 2 % loss


def test_generation_is_deterministic():
    a = substation.generate(7, 20, "bias8")[2]
    b = substation.generate(7, 20, "bias8")[2]
    assert [(m.src, m.seq, m.val, m.tarr) for m in a] == [(m.src, m.seq, m.val, m.tarr) for m in b]


def test_unknown_attack_rejected():
    with pytest.raises(ValueError):
        substation.generate(1, 0, "bogus")


@pytest.mark.parametrize("attack", ["relabel", "bias8", "bias2.5", "ratefalse"])
def test_attacks_produce_adversarial_messages(attack):
    _, _, msgs = substation.generate(102, 20, attack)
    adv = [m for m in msgs if m.adv]
    assert adv
    if attack == "relabel":
        assert all(m.src == "fc" and m.claim == "obs" for m in adv)


def test_wire_roundtrip_is_lossless(run40):
    T, cr, msgs = run40
    reg = wire.build_registry()
    sent = wire.transmit(msgs[:2000], reg)
    for a, b in zip(msgs[:2000], sent, strict=True):
        assert (a.src, a.seq, a.claim, a.tacq, a.val, a.rate, a.conf) == \
            (b.src, b.seq, b.claim, b.tacq, b.val, b.rate, b.conf)


def test_wire_gives_identical_metrics(run40):
    T, cr, msgs = run40
    reg = wire.build_registry()
    sent = wire.transmit(msgs, reg)
    for cfg in (receivers.RA_FULL, {"kind": "tracker"}, {"kind": "fixed"}):
        assert repr(receivers.run(T, cr, msgs, cfg)) == repr(receivers.run(T, cr, sent, cfg))


def test_payload_only_is_worst_and_regrounding_best(run40):
    T, cr, msgs = run40
    u = {k: receivers.run(T, cr, msgs, {"kind": k})["unsafe"]
         for k in ("payload", "fixed", "tracker", "regr")}
    assert u["payload"] > u["fixed"] > u["tracker"] > u["regr"]


def test_type_attestation_blocks_relabel():
    T, cr, msgs = substation.generate(103, 20, "relabel")
    on = receivers.run(T, cr, msgs, receivers.RA_FULL)
    off = receivers.run(T, cr, msgs, dict(receivers.RA_FULL, types=False))
    assert on["unsafe"] < off["unsafe"]


def test_metrics_are_percentages(run40):
    T, cr, msgs = run40
    r = receivers.run(T, cr, msgs, {"kind": "regr"})
    for k in ("unsafe", "avail", "missed"):
        assert 0.0 <= r[k] <= 100.0
    assert math.isnan(r["harm"])


def test_braking_gap_is_continuous_and_has_events():
    g, crossings, msgs = braking.generate(101)
    assert len(crossings) == 8
    assert max(abs(g[t] - g[t - 1]) for t in range(1, braking.DUR)) < 0.02
    assert {m.mod for m in msgs} == {"radar", "camera", "forecast"}
    assert any(m.rtype == "syn" for m in msgs)


def test_type_aware_fusion_beats_untyped():
    g, cr, msgs = braking.generate(104)
    res = {k: braking.run(g, cr, msgs, k)["unsafe"] for k in braking.FUSIONS}
    assert res["ra"] < res["aligned"] < res["naive"]


def test_unknown_fusion_rejected():
    g, cr, msgs = braking.generate(101)
    with pytest.raises(ValueError):
        braking.run(g, cr, msgs, "magic")
