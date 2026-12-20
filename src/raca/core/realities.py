"""Operational reality types, uses, outcomes, and the default actuation policy.

This module encodes Table II of the article. A *reality type* states how a
claim relates to the physical world and to time. It is independent of the
*modality* (camera, radar, temperature probe, text) that carries the claim.
"""
from __future__ import annotations

from enum import IntEnum
from typing import Mapping


class RealityType(IntEnum):
    """Wire codes for operational reality types (small integers for CBOR)."""

    OBSERVATION = 1      # physical sensor, present
    RECONSTRUCTED = 2    # AI model, estimated present
    SYNTHETIC = 3        # generative model, estimated present
    TWIN = 4             # digital twin, synchronized present
    PREDICTION = 5       # world model, future
    SIMULATION = 6       # simulator, hypothetical
    INTENT = 7           # embodied agent, belief or intent
    MEMORY = 8           # AI memory, historical

    @property
    def is_generated(self) -> bool:
        """True for every type that is not a direct physical observation."""
        return self is not RealityType.OBSERVATION

    @property
    def describes_present(self) -> bool:
        return self in (RealityType.OBSERVATION, RealityType.RECONSTRUCTED,
                        RealityType.SYNTHETIC, RealityType.TWIN)


class Use(IntEnum):
    """Requested use of a reality at the receiver."""

    LOGGING = 1
    MONITORING = 2
    PLANNING = 3
    ACTUATION = 4


class Outcome(IntEnum):
    """Receiver decisions. Each admission yields exactly one outcome."""

    ACCEPT = 1
    DELAY = 2
    REQUEST_EVIDENCE = 3
    REJECT = 4


#: Default policy for ACTUATION (Table II). Deployments may tighten it.
#: Types not listed here are always rejected for actuation.
DEFAULT_ACTUATION_POLICY: Mapping[RealityType, Outcome] = {
    RealityType.OBSERVATION: Outcome.ACCEPT,
    RealityType.RECONSTRUCTED: Outcome.ACCEPT,        # after evidence appraisal
    RealityType.SYNTHETIC: Outcome.REQUEST_EVIDENCE,
    RealityType.TWIN: Outcome.ACCEPT,                 # within synchronization bound
    RealityType.PREDICTION: Outcome.DELAY,
    RealityType.SIMULATION: Outcome.REJECT,
    RealityType.INTENT: Outcome.REQUEST_EVIDENCE,     # needs evidence + authorization
    RealityType.MEMORY: Outcome.REJECT,
}

#: Uses that every type may serve without the actuation policy.
NON_ACTUATION_USES = frozenset({Use.LOGGING, Use.MONITORING})


def policy_outcome(rtype: RealityType, use: Use,
                   policy: Mapping[RealityType, Outcome] = DEFAULT_ACTUATION_POLICY) -> Outcome:
    """Outcome of the permitted-use check for a given type and requested use."""
    if use in NON_ACTUATION_USES:
        return Outcome.ACCEPT
    if use is Use.PLANNING:
        return Outcome.REJECT if rtype is RealityType.MEMORY else Outcome.ACCEPT
    return policy.get(rtype, Outcome.REJECT)


def most_restrictive(types: "list[RealityType]") -> RealityType:
    """Type inherited by a derived (fused) claim.

    Ordering follows how far a claim is from a direct present observation.
    A fused estimate supported by a prediction cannot become an observation.
    """
    order = [RealityType.OBSERVATION, RealityType.TWIN, RealityType.RECONSTRUCTED,
             RealityType.SYNTHETIC, RealityType.INTENT, RealityType.PREDICTION,
             RealityType.MEMORY, RealityType.SIMULATION]
    if not types:
        raise ValueError("a derived claim needs at least one input")
    return max(types, key=order.index)


#: Short codes used by the companion simulators, mapped to wire types.
SHORT_CODES: Mapping[str, RealityType] = {
    "obs": RealityType.OBSERVATION,
    "rec": RealityType.RECONSTRUCTED,
    "syn": RealityType.SYNTHETIC,
    "twin": RealityType.TWIN,
    "fc": RealityType.PREDICTION,
    "pred": RealityType.PREDICTION,
    "sim": RealityType.SIMULATION,
}
CODE_OF = {
    RealityType.OBSERVATION: "obs", RealityType.RECONSTRUCTED: "rec",
    RealityType.SYNTHETIC: "syn", RealityType.TWIN: "twin",
    RealityType.PREDICTION: "fc", RealityType.SIMULATION: "sim",
}
