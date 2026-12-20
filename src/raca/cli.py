"""Command-line interface: ``raca run|verify|figures|demo|calibrate|overhead``."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import List, Optional

import raca
from raca import runio

EXPERIMENTS = ("e1", "e2", "e3")


def _seeds(text: Optional[str]) -> Optional[List[int]]:
    if not text:
        return None
    out: List[int] = []
    for part in text.split(","):
        if "-" in part:
            a, b = part.split("-")
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def cmd_run(args) -> int:
    from raca.experiments import e1_rate, e2_ablation, e3_fusion
    from raca.experiments.common import stderr_reporter

    outdir = runio.ensure_dir(args.out)
    report = stderr_reporter(args.quiet)
    which = EXPERIMENTS if args.experiment == "all" else (args.experiment,)
    seeds = _seeds(args.seeds)
    written = []
    report(runio.env_summary())
    for name in which:
        t0 = time.perf_counter()
        if name == "e1":
            rows = e1_rate.run(seeds=seeds, use_wire=not args.no_wire, report=report)
        elif name == "e2":
            rows = e2_ablation.run(seeds=seeds, use_wire=not args.no_wire, report=report)
        else:
            rows = e3_fusion.run(seeds=seeds, report=report)
        path = runio.write_csv(rows, outdir / f"{name}.csv")
        written.append(path)
        report(f"{name}: {len(rows)} rows -> {path} ({time.perf_counter() - t0:.1f} s)")
    all_files = [outdir / f"{n}.csv" for n in EXPERIMENTS]
    runio.write_manifest(outdir, all_files, {"seeds": seeds or "default (101-110)",
                                             "wire_layer": not args.no_wire})
    if seeds is None:
        status = runio.verify(outdir)
        relevant = {k: v for k, v in status.items() if k.split(".")[0] in which}
        report("checksums: " + ", ".join(f"{k}={v}" for k, v in relevant.items()))
        if any(v == "mismatch" for v in relevant.values()):
            report("WARNING: results differ from the published checksums")
            return 2
    else:
        report("custom seeds: checksum comparison skipped")
    return 0


def cmd_verify(args) -> int:
    status = runio.verify(Path(args.out))
    for name, st in status.items():
        print(f"{'not run' if st == 'missing' else st:>9}  {name}")
    if any(v == "mismatch" for v in status.values()):
        return 1
    if args.strict and any(v == "missing" for v in status.values()):
        return 1
    if all(v == "missing" for v in status.values()):
        print(f"no results found in {args.out}; run `raca run all` first")
        return 1
    return 0


def cmd_figures(args) -> int:
    from raca import plots
    res, out = Path(args.results), Path(args.out)
    for name, fn in (("e1", plots.plot_e1), ("e2", plots.plot_e2), ("e3", plots.plot_e3)):
        if (res / f"{name}.csv").exists():
            print(fn(res, out / f"{name}.png"))
    return 0


def cmd_calibrate(args) -> int:
    from raca.experiments import calibration
    result = calibration.run(seeds=_seeds(args.seeds))
    print(json.dumps(result, indent=2))
    return 0 if result.get("threshold") is not None else 1


def cmd_overhead(args) -> int:
    from raca.experiments import overhead
    print(json.dumps(overhead.run(n=args.n), indent=2))
    return 0


def cmd_demo(args) -> int:
    """The 95 degC example of the article, run through the full pipeline."""
    from raca.core.pipeline import AdmissionPipeline, ConsistencyMonitor, ReGrounding
    from raca.core.rcu import RCU, encode_rcu
    from raca.core.realities import RealityType, Use
    from raca.sim.wire import build_registry

    reg = build_registry()
    pipe = AdmissionPipeline(registry=reg, freshness=ReGrounding(),
                             consistency=ConsistencyMonitor(sequential=False))
    now = 10_000.0
    cases = [
        ("sensor observation, conf 0.98", 1, RealityType.OBSERVATION, 0.98),
        ("world-model forecast, conf 0.72", 5, RealityType.PREDICTION, 0.72),
        ("simulated contingency, conf 0.85", 6, RealityType.SIMULATION, 0.85),
        ("forecast relabeled as observation", 5, RealityType.OBSERVATION, 0.98),
    ]
    print("Same payload (95.0 degC), different realities, use = actuation:\n")
    for k, (label, src, rtype, conf) in enumerate(cases, start=1):
        rcu = RCU(src=src, seq=k, rtype=rtype, t_acq=now - 10, value=95.0,
                  rate=0.0, confidence=conf)
        d = pipe.admit(encode_rcu(rcu, reg.require_key(src)), now=now, use=Use.ACTUATION)
        print(f"  {label:<36} -> {d.outcome.name:<16} ({d.reason.value})")
    print("\nConfidence alone would rank the simulation above the forecast;"
          "\ntype, producer credential, and permitted use decide instead.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="raca", description=raca.__doc__.splitlines()[0])
    p.add_argument("--version", action="version", version=f"raca-sim {raca.__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", help="run companion experiments and write CSVs")
    r.add_argument("experiment", choices=EXPERIMENTS + ("all",))
    r.add_argument("--out", default="results")
    r.add_argument("--seeds", help="e.g. 101-110 or 1,2,3 (default: published seeds)")
    r.add_argument("--no-wire", action="store_true", help="skip RCU encoding (faster, same results)")
    r.add_argument("--quiet", action="store_true")
    r.set_defaults(func=cmd_run)

    v = sub.add_parser("verify", help="compare result CSVs with published checksums")
    v.add_argument("--out", default="results")
    v.add_argument("--strict", action="store_true", help="fail if any experiment was not run")
    v.set_defaults(func=cmd_verify)

    f = sub.add_parser("figures", help="plot figures from result CSVs (needs matplotlib)")
    f.add_argument("--results", default="results")
    f.add_argument("--out", default="figures")
    f.set_defaults(func=cmd_figures)

    c = sub.add_parser("calibrate", help="re-derive the sequential-test threshold")
    c.add_argument("--seeds", help="pilot seeds (default 1-5)")
    c.set_defaults(func=cmd_calibrate)

    o = sub.add_parser("overhead", help="measure RCU size and processing time")
    o.add_argument("-n", type=int, default=20000)
    o.set_defaults(func=cmd_overhead)

    d = sub.add_parser("demo", help="the 95 degC example through the admission pipeline")
    d.set_defaults(func=cmd_demo)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BrokenPipeError:            # output piped into `head` and similar
        sys.stderr.close()
        return 0
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
