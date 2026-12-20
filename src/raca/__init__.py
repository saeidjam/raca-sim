"""raca-sim: reference implementation and companion simulations for
"Reality-Aware Communications for Secure Multimodal Embodied IoT".

The package has two layers:

* ``raca.core``: the Reality Communication Unit (RCU), its deterministic CBOR
  encoding with a COSE_Mac0-style HMAC-SHA-256 trailer, producer credentials,
  and a generic seven-check admission pipeline.
* ``raca.sim`` and ``raca.experiments``: the companion simulations (E1-E3)
  reported in Section VI-E of the article.

The main-study results of the article (Table III, Fig. 2a-b, Fig. 3a) were
produced with the authors' original simulator, which is not part of this
package. See ``docs/REPRODUCIBILITY.md``.
"""

__version__ = "1.0.0"

from raca.core.rcu import RCU, decode_rcu, encode_rcu  # noqa: E402,F401
from raca.core.realities import Outcome, RealityType, Use  # noqa: E402,F401
