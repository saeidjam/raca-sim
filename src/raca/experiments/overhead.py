"""Measured RCU size and processing cost of this implementation.

Reports the encoded size of each RCU block, the size of an equivalent
payload-only message with the same 32-byte tag, and the time to encode and to
decode+verify. These numbers characterize this Python implementation on the
machine that runs it; they are not the article's prototype figures.
"""
from __future__ import annotations

import platform
import time
from typing import Dict

from raca.core import cbor
from raca.core.credentials import derive_key
from raca.core.pipeline import AdmissionPipeline, ConsistencyMonitor, ReGrounding
from raca.core.rcu import RCU, decode_rcu, encode_rcu, size_breakdown
from raca.core.realities import RealityType, Use
from raca.sim.wire import build_registry


def _bench(fn, n: int) -> float:
    t0 = time.perf_counter()
    for _ in range(n):
        fn()
    return (time.perf_counter() - t0) / n * 1e6


def run(n: int = 20000) -> Dict:
    reg = build_registry()
    key = reg.require_key(1)
    rcu = RCU(src=1, seq=12345, rtype=RealityType.OBSERVATION, t_acq=1_234_567,
              value=95.04, validity_ms=50, rate=0.041, confidence=0.98,
              evidence_ref=bytes(8), use=Use.ACTUATION, risk=2)
    data = encode_rcu(rcu, key)
    payload_only = cbor.dumps([cbor.dumps({1: 5}), {}, cbor.dumps([{1: 1, 3: 12345}, 95.04]),
                               bytes(32)])
    pipe = AdmissionPipeline(registry=reg, freshness=ReGrounding(),
                             consistency=ConsistencyMonitor())
    seq = [12345]

    def admit():
        seq[0] += 1
        r = RCU(src=1, seq=seq[0], rtype=RealityType.OBSERVATION, t_acq=1_234_567,
                value=95.04, rate=0.041, confidence=0.98)
        pipe.admit(encode_rcu(r, key), now=1_234_600)

    return {
        "sizes_bytes": size_breakdown(rcu, key),
        "payload_only_bytes": len(payload_only),
        "increment_bytes": len(data) - len(payload_only),
        "encode_us": round(_bench(lambda: encode_rcu(rcu, key), n), 2),
        "decode_verify_us": round(_bench(lambda: decode_rcu(data, reg.key_for), n), 2),
        "encode_plus_pipeline_us": round(_bench(admit, n // 4), 2),
        "python": platform.python_version(),
        "machine": platform.machine(),
    }


_ = derive_key  # re-exported for users who build their own registries
