"""Byte-level wire layer for the substation simulation.

With the wire layer enabled (the default), every simulated message is
serialized as an RCU (CBOR + COSE_Mac0 HMAC-SHA-256), then parsed and verified
by the receiver before any admission logic runs. Only fields that are on the
wire reach the receiver; ground-truth labels travel in a side channel that the
receivers do not read.

Because floats are encoded as float64 and integers exactly, the round trip is
lossless and the results are bit-identical to running without the wire layer.
``raca run e1 --no-wire`` skips the encoding for speed; the reproducibility
test checks that both paths agree.
"""
from __future__ import annotations

from typing import Iterable, List, Tuple

from raca.core.credentials import Credential, CredentialRegistry, derive_key
from raca.core.rcu import RCU, decode_rcu, encode_rcu
from raca.core.realities import CODE_OF, SHORT_CODES, RealityType
from raca.sim.substation import PERMITTED, Msg

SOURCE_IDS = {"s1": 1, "s2": 2, "rec": 3, "twin": 4, "fc": 5, "sim": 6}
SOURCE_NAMES = {v: k for k, v in SOURCE_IDS.items()}
MASTER_KEY = b"raca-sim demo master key (not for deployment)"


def build_registry(master: bytes = MASTER_KEY) -> CredentialRegistry:
    """Credentials for the six substation producers (Table II types)."""
    reg = CredentialRegistry()
    for name, pid in SOURCE_IDS.items():
        types = frozenset(SHORT_CODES[c] for c in PERMITTED[name])
        reg.issue(Credential(producer_id=pid, key=derive_key(master, pid),
                             permitted_types=types, label=name))
    return reg


def to_rcu(m: Msg) -> RCU:
    """The on-wire view of a message: what the producer claims."""
    return RCU(src=SOURCE_IDS[m.src], seq=m.seq, rtype=SHORT_CODES[m.claim],
               t_acq=m.tacq, value=m.val, rate=m.rate, confidence=m.conf)


def transmit(msgs: Iterable[Msg], registry: CredentialRegistry) -> List[Msg]:
    """Encode, authenticate, decode and verify every message.

    Returns new message objects rebuilt only from verified wire fields plus the
    arrival time and evaluation labels. Raises if any message fails to verify,
    because the companion scenarios contain no tampering on the wire.
    """
    out: List[Msg] = []
    for m in msgs:
        data = encode_rcu(to_rcu(m), registry.require_key(SOURCE_IDS[m.src]))
        r = decode_rcu(data, registry.key_for)
        out.append(Msg(src=SOURCE_NAMES[r.src], rtype=m.rtype, tacq=r.t_acq, tarr=m.tarr,
                       val=r.value, rate=r.rate, conf=r.confidence, adv=m.adv,
                       genuine_ok=m.genuine_ok, seq=r.seq, claim=CODE_OF[r.rtype]))
    return out


def wire_stats(msgs: Iterable[Msg], registry: CredentialRegistry) -> Tuple[int, int]:
    """(number of messages, total encoded bytes)."""
    n = total = 0
    for m in msgs:
        total += len(encode_rcu(to_rcu(m), registry.require_key(SOURCE_IDS[m.src])))
        n += 1
    return n, total


assert all(t in RealityType for t in SHORT_CODES.values())
