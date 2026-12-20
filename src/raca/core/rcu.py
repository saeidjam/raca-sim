"""Reality Communication Unit (RCU): data model and wire format.

Wire format (all CBOR, deterministic)::

    COSE_Mac0 = [
        protected   : bstr .cbor {1: 5},     ; alg = HMAC 256/256 (RFC 9053)
        unprotected : {},
        payload     : bstr .cbor RCUBody,
        tag         : bstr (32 bytes)
    ]

    RCUBody = [
        header   : {1: src, 2: dst, 3: seq, 4: flags},
        metadata : {1: type, 2: t_acq, ?3: validity, ?4: horizon,
                    ?5: rate, ?6: sync_age},
        value    : any,
        trust    : {?1: confidence, ?2: evidence_ref, ?3: use, ?4: risk}
    ]

The tag is HMAC-SHA-256 over the COSE ``MAC_structure``
``["MAC0", protected, external_aad, payload]`` (RFC 9052 Section 6.3).
Optional fields are omitted when absent, which keeps the unit compact.

A shared symmetric key lets every key holder forge RCUs. Deployments with
untrusted receivers should use COSE_Sign1 with a public-key signature
instead; see ``docs/RCU_FORMAT.md``.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from raca.core import cbor
from raca.core.realities import RealityType, Use

__all__ = ["RCU", "encode_rcu", "decode_rcu", "RCUError", "StructureError",
           "IntegrityError", "size_breakdown", "ALG_HMAC_256_256"]

ALG_HMAC_256_256 = 5
_PROTECTED = cbor.dumps({1: ALG_HMAC_256_256})
_EXTERNAL_AAD = b""


class RCUError(Exception):
    """Base class for RCU decoding failures."""


class StructureError(RCUError):
    """The bytes are not a well-formed RCU (admission check 1)."""


class IntegrityError(RCUError):
    """The MAC does not verify, or the key is unknown (admission check 2)."""


@dataclass(frozen=True)
class RCU:
    """One communicated operational reality with its claimed status.

    Every field except ``src``, ``seq`` and the integrity trailer is a *claim*
    that the receiver must check; authentication binds the claim to a key, it
    does not make the claim true.
    """

    src: int
    seq: int
    rtype: RealityType
    t_acq: float
    value: Any
    dst: int = 0
    flags: int = 0
    validity_ms: Optional[float] = None
    horizon_ms: Optional[float] = None
    rate: Optional[float] = None
    sync_age_ms: Optional[float] = None
    confidence: Optional[float] = None
    evidence_ref: Optional[bytes] = None
    use: Optional[Use] = None
    risk: Optional[int] = None
    extra: Dict[int, Any] = field(default_factory=dict, compare=False)

    # ------------------------------------------------------------ helpers
    def body(self) -> list:
        header = {1: self.src, 2: self.dst, 3: self.seq, 4: self.flags}
        meta: Dict[int, Any] = {1: int(self.rtype), 2: self.t_acq}
        for key, val in ((3, self.validity_ms), (4, self.horizon_ms),
                         (5, self.rate), (6, self.sync_age_ms)):
            if val is not None:
                meta[key] = val
        trust: Dict[int, Any] = {}
        if self.confidence is not None:
            trust[1] = self.confidence
        if self.evidence_ref is not None:
            if len(self.evidence_ref) != 8:
                raise ValueError("evidence_ref must be a 64-bit (8-byte) reference")
            trust[2] = self.evidence_ref
        if self.use is not None:
            trust[3] = int(self.use)
        if self.risk is not None:
            trust[4] = self.risk
        return [header, meta, self.value, trust]


def _mac(key: bytes, payload: bytes) -> bytes:
    mac_structure = cbor.dumps(["MAC0", _PROTECTED, _EXTERNAL_AAD, payload])
    return hmac.new(key, mac_structure, hashlib.sha256).digest()


def encode_rcu(rcu: RCU, key: bytes) -> bytes:
    """Serialize and authenticate an RCU."""
    payload = cbor.dumps(rcu.body())
    return cbor.dumps([_PROTECTED, {}, payload, _mac(key, payload)])


KeyLookup = Callable[[int], Optional[bytes]]


def decode_rcu(data: bytes, key_for: KeyLookup) -> RCU:
    """Parse and verify an RCU.

    Raises :class:`StructureError` for malformed input (check 1) and
    :class:`IntegrityError` for an unknown source or a bad tag (check 2).
    The source identifier is read before verification only to select the key;
    nothing else is trusted until the tag verifies.
    """
    try:
        outer = cbor.loads(data)
    except cbor.CBORDecodeError as exc:
        raise StructureError(str(exc)) from exc
    if not (isinstance(outer, list) and len(outer) == 4):
        raise StructureError("not a COSE_Mac0 array")
    protected, unprotected, payload, tag = outer
    if protected != _PROTECTED or not isinstance(unprotected, dict):
        raise StructureError("unsupported protected header")
    if not isinstance(payload, bytes) or not isinstance(tag, bytes) or len(tag) != 32:
        raise StructureError("bad payload or tag")
    try:
        body = cbor.loads(payload)
        header, meta, value, trust = body
        src, seq = header[1], header[3]
        rtype = RealityType(meta[1])
        t_acq = meta[2]
    except (cbor.CBORDecodeError, ValueError, KeyError, TypeError) as exc:
        raise StructureError(f"malformed RCU body: {exc}") from exc
    key = key_for(src)
    if key is None:
        raise IntegrityError(f"no key for source {src}")
    if not hmac.compare_digest(_mac(key, payload), tag):
        raise IntegrityError("MAC verification failed")
    return RCU(
        src=src, seq=seq, rtype=rtype, t_acq=t_acq, value=value,
        dst=header.get(2, 0), flags=header.get(4, 0),
        validity_ms=meta.get(3), horizon_ms=meta.get(4), rate=meta.get(5),
        sync_age_ms=meta.get(6), confidence=trust.get(1), evidence_ref=trust.get(2),
        use=Use(trust[3]) if 3 in trust else None, risk=trust.get(4),
    )


def size_breakdown(rcu: RCU, key: bytes) -> Dict[str, int]:
    """Encoded size of each block of an RCU, in bytes (measured, not assumed)."""
    header, meta, value, trust = rcu.body()
    sizes = {
        "header": len(cbor.dumps(header)),
        "metadata": len(cbor.dumps(meta)),
        "payload": len(cbor.dumps(value)),
        "trust": len(cbor.dumps(trust)),
        "tag": 32,
    }
    total = len(encode_rcu(rcu, key))
    sizes["framing"] = total - sum(sizes.values())
    sizes["total"] = total
    return sizes
