# Experiments

## E1: who should estimate the rate?

* Scenario: substation, attack-free, added delay 0-100 ms, seeds 101-110.
* Receivers: payload-only; RA with a 50-ms fixed window; RA with a
  receiver-side alpha-beta tracker (a = 0.5, b = 0.1) and a 100-ms age bound;
  RA with rate re-grounding (declared rate) and a 100-ms age bound.
* Key assumption: producers sample internally at 1 kHz and declare a
  least-squares rate over 20 samples, while the receiver sees transmissions
  every 8 ms with 2 % loss. With equal sampling, the two would converge.
* Output: `e1.csv` (unsafe, availability, missed trips, false trips; mean and
  sample standard deviation over seeds).

## E2: ablation of RA full

* Scenario: substation, 20 ms, seeds 101-110.
* Attacks: `relabel` (forecaster labels 2/3 of forecasts as observations with
  its valid key, confidence 0.98), `bias8` and `bias2.5` (sensor s1 adds a
  bias during campaigns covering ~40 % of the run), `ratefalse` (sensor s2
  declares 0.2 °C/ms on genuine values during campaigns).
* Variants: full; without type attestation; without use scope; without
  consistency (and therefore without the sequential test); without the
  sequential test; without the rate bound.
* Output: `e2.csv` (harmful acceptance, unsafe, availability, missed).

## E3: simulated camera-radar fusion

* Scenario: 8 continuous closing events per 60 s run, 40 ms network delay,
  seeds 101-110.
* Sensors: radar 20 Hz (sd 0.10 m); camera 30 Hz after 50 ms processing
  (sd 2 % of range); inpainted frames during ~25 % occlusion; world-model
  forecast 10 Hz with 300-ms horizon; optional +3 m camera bias.
* Fusion: naive (arrival time, no types), aligned (acquisition time +
  declared rates), RA (aligned + type inheritance + conflict check).
* Two assumptions for the declared uncertainty of inpainted frames:
  camera-like and inflated to 0.6 m. Both are reported.
* Output: `e3.csv`.

## Metrics

| Metric | Definition |
|---|---|
| unsafe (substation) | % of actuation decisions that rely on adversarial content, or on a value > 2 °C from the true state at decision time |
| availability | % of accurate, genuine present-state messages that are accepted |
| missed trip | overload episode without a trip in (crossing − 1000 ms, crossing + 100 ms] |
| false trip | trip decision while the true temperature is below 93 °C |
| harm | % of adversarial messages accepted with a value > 2 °C off |
| unsafe (braking) | % of fused decisions with a gap error > 0.75 m |
| missed brake | closing event without a brake in (crossing − 1500 ms, crossing + 100 ms] |
