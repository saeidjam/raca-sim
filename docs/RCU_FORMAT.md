# RCU wire format

All structures are deterministic CBOR (RFC 8949 §4.2.1): shortest integer
heads, definite lengths, map keys sorted by encoded bytes. Floats are always
float64.

```
COSE_Mac0 = [
  protected   : bstr .cbor {1: 5},        ; alg 5 = HMAC 256/256 (RFC 9053)
  unprotected : {},
  payload     : bstr .cbor RCUBody,
  tag         : bstr .size 32
]

RCUBody = [
  header   : { 1: src (uint), 2: dst (uint), 3: seq (uint), 4: flags (uint) },
  metadata : { 1: type (uint), 2: t_acq (number),
               ? 3: validity_ms, ? 4: horizon_ms, ? 5: rate, ? 6: sync_age_ms },
  value    : any,
  trust    : { ? 1: confidence, ? 2: evidence_ref (bstr .size 8),
               ? 3: use (uint), ? 4: risk (uint) }
]
```

The tag is `HMAC-SHA-256(key, CBOR(["MAC0", protected, h'', payload]))`, the
COSE `MAC_structure` of RFC 9052 §6.3.

## Reality type codes

| Code | Type | Default for actuation |
|---|---|---|
| 1 | observation | accept after checks; bound any projection |
| 2 | reconstructed | accept after evidence appraisal |
| 3 | synthetic | request evidence |
| 4 | twin state | accept within synchronization bound |
| 5 | prediction | delay and request corroboration |
| 6 | simulation | reject; planning only |
| 7 | belief / intent | evidence plus separate action authorization |
| 8 | memory | historical analysis only |

## Use codes

1 logging, 2 monitoring, 3 planning, 4 actuation.

## Admission checks (Section V)

1. structure, 2. integrity, 3. producer-bound type (and rate bound),
4. replay window, 5. freshness, 6. permitted use, 7. evidential consistency.
Failures 1-5 reject; 6 yields the type's policy outcome; 7 requests evidence.

## Security notes

* **Symmetric keys.** With HMAC, any holder of a producer key can forge that
  producer's RCUs. When receivers or intermediaries are not fully trusted, use
  `COSE_Sign1` with Ed25519 (64-byte signature, 32 bytes more than the tag).
* **Claims are not facts.** Authentication binds a claim to a key; it does not
  make a value physically correct. Consistency with independent evidence is
  the only check that constrains a compromised but authenticated producer.
* **Metadata.** Type, scope, and evidence references can reveal context.
  Encrypt what intermediaries do not need.
* **Size.** The encoded size depends on which optional fields are present and
  on float encoding; `raca overhead` reports this implementation's numbers.
