# Changelog

## 1.0.0 (2026-12-20)

* First public release accompanying the article submission.
* RCU reference implementation: deterministic CBOR, COSE_Mac0-style
  HMAC-SHA-256, producer credentials, seven-check admission pipeline.
* Companion experiments E1 (declared rate vs. receiver tracker), E2 (ablation)
  and E3 (simulated camera-radar fusion), with published checksums.
* Byte-level wire layer enabled by default; results identical with `--no-wire`.
