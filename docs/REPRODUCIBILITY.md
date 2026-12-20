# Reproducibility

## What is reproduced

| Output | Article | Seeds | Checksum |
|---|---|---|---|
| `e1.csv` | Fig. 2c, Sec. VI-E | 101-110 | `src/raca/checksums.sha256` |
| `e2.csv` | Fig. 3b, Sec. VI-E | 101-110 | idem |
| `e3.csv` | Sec. VI-E | 101-110 | idem |
| threshold 1.6 °C | Sec. VI-E | pilot 1-5 | `raca calibrate` |

`raca run all` writes the CSVs and a `manifest.json` with the package version,
git commit, Python version, platform, and the SHA-256 of every output.
`raca verify` compares the outputs with the published checksums.

## What is not reproduced here

The main-study results (Table III, Fig. 2a-b, Fig. 3a, and the numbers in
Sections VI-B to VI-D) come from the authors' original simulator. That code
base is separate from this repository. The companion simulators were written
from the article's description without reusing its code, so their absolute
values differ and should not be pooled with the main study.

## Determinism

* All randomness comes from `random.Random(seed)`; no global state, no
  wall-clock input, no threads.
* The order of random draws in `raca/sim/substation.py` and
  `raca/sim/braking.py` defines the results. Changing that order, a constant,
  or a receiver rule changes the CSVs; `tests/test_reproducibility.py` fails
  and the checksums must be regenerated and documented in `CHANGELOG.md`.
* The CBOR encoding uses float64 for every float, so the wire layer is
  lossless; `--no-wire` produces identical files.
* Results were verified on CPython 3.13 (x86_64). CPython's `random` module
  is stable across versions for `random()`, `uniform()`, `gauss()` and
  `expovariate()` with the same seed; CI checks 3.10-3.13.

## Calibration rule (fixed before the reported runs)

The sequential-test threshold is the smallest value, in 0.1 °C steps from
0.4 °C, that keeps honest-sensor quarantine below 1 % of their messages on
pilot seeds 1-5 (attack-free, 20 ms). The reported seeds are never used.

## Development history that affects the numbers

Two corrections were made to the companion simulators before the reported
runs, and both are reflected in the code:

1. The sequential test uses only physical sensors as independent witnesses,
   with a signed residual average. An earlier version averaged absolute
   residuals and counted reconstructions and twin states as independent,
   although both derive from the same sensors.
2. In the braking simulator, closing events start from the current gap and do
   not overlap (an assertion enforces continuity), and the brake re-arms with
   a 5 m hysteresis.
