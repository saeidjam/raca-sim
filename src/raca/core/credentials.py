"""Producer credentials: which reality types a key may claim, and how fast.

In a deployment a credential would be issued after remote attestation, for
example as an IETF RATS attestation result carried in an Entity Attestation
Token (RFC 9334, RFC 9711). This module models only the *result* of that
process: a static, revocable binding of a key to permitted types and a
maximum declared rate. Remote attestation itself is not implemented.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, Iterator, Optional, Set

from raca.core.realities import RealityType

__all__ = ["Credential", "CredentialRegistry", "derive_key"]


def derive_key(master: bytes, producer_id: int) -> bytes:
    """Deterministic per-producer key for simulations (not for deployment)."""
    return hashlib.sha256(master + producer_id.to_bytes(4, "big")).digest()


@dataclass(frozen=True)
class Credential:
    producer_id: int
    key: bytes
    permitted_types: FrozenSet[RealityType]
    max_rate: Optional[float] = None          # bound on |declared rate|, units per ms
    not_before: float = float("-inf")
    not_after: float = float("inf")
    label: str = ""

    def permits(self, rtype: RealityType) -> bool:
        return rtype in self.permitted_types

    def rate_ok(self, rate: Optional[float]) -> bool:
        return rate is None or self.max_rate is None or abs(rate) <= self.max_rate

    def valid_at(self, t: float) -> bool:
        return self.not_before <= t <= self.not_after


@dataclass
class CredentialRegistry:
    """Receiver-side view of issued credentials, with revocation."""

    _creds: Dict[int, Credential] = field(default_factory=dict)
    _revoked: Set[int] = field(default_factory=set)

    def issue(self, cred: Credential) -> None:
        if cred.producer_id in self._creds:
            raise ValueError(f"producer {cred.producer_id} already has a credential")
        self._creds[cred.producer_id] = cred

    def revoke(self, producer_id: int) -> None:
        self._revoked.add(producer_id)

    def get(self, producer_id: int, t: Optional[float] = None) -> Optional[Credential]:
        cred = self._creds.get(producer_id)
        if cred is None or producer_id in self._revoked:
            return None
        if t is not None and not cred.valid_at(t):
            return None
        return cred

    def key_for(self, producer_id: int) -> Optional[bytes]:
        cred = self.get(producer_id)
        return None if cred is None else cred.key

    def require_key(self, producer_id: int) -> bytes:
        """Key of a valid producer; raises ``KeyError`` if unknown or revoked."""
        key = self.key_for(producer_id)
        if key is None:
            raise KeyError(f"no valid credential for producer {producer_id}")
        return key

    def __iter__(self) -> Iterator[Credential]:
        return iter(self._creds.values())

    def __len__(self) -> int:
        return len(self._creds)
