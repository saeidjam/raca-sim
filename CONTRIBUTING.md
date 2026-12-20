# Contributing

* Run `pytest` (and `RACA_FULL=1 pytest` before a release) and `ruff check .`.
* Any change to `src/raca/sim/` that alters random draws, constants, or
  receiver rules changes the published results. Such changes need a new
  checksum file, a version bump, and a CHANGELOG entry that states which
  numbers changed and why.
* New experiments go in `src/raca/experiments/` with a CLI entry, a docs entry
  in `docs/EXPERIMENTS.md`, and a checksum.
