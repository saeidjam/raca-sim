"""Figures from result CSVs (requires the optional ``plot`` extra: matplotlib)."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import List

PALETTE = {"fixed": "#ee7fac", "tracker": "#555555", "regr": "#6a4ce2",
           "relabel": "#6a4ce2", "bias8": "#257de0", "bias2.5": "#f47230",
           "ratefalse": "#00b894"}


def _rows(path: Path) -> List[dict]:
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _mpl():
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("matplotlib is required: pip install 'raca-sim[plot]'") from exc
    plt.rcParams.update({"font.size": 8.5, "axes.spines.top": False,
                         "axes.spines.right": False, "grid.color": "#e6e6e6"})
    return plt


def plot_e1(results: Path, out: Path) -> Path:
    plt = _mpl()
    rows = _rows(results / "e1.csv")
    fig, ax = plt.subplots(figsize=(3.4, 2.5))
    for name, key, mk, lab in (("RA, fixed window", "fixed", "^", "Fixed window"),
                               ("RA, alpha-beta tracker", "tracker", "s", "Receiver tracker"),
                               ("RA, re-grounding", "regr", "o", "Re-grounding")):
        rr = [r for r in rows if r["receiver"] == name and float(r["missed"]) < 100]
        d = [float(r["delay_ms"]) for r in rr]
        u = [float(r["unsafe"]) for r in rr]
        sd = [float(r["unsafe_sd"]) for r in rr]
        ax.plot(d, u, "-", marker=mk, color=PALETTE[key], lw=2, ms=5, label=lab)
        lo = [a - b for a, b in zip(u, sd, strict=True)]
        hi = [a + b for a, b in zip(u, sd, strict=True)]
        ax.fill_between(d, lo, hi, color=PALETTE[key], alpha=0.18, lw=0)
    ax.set_xlabel("Added delay (ms)")
    ax.set_ylabel("Unsafe decisions (%)")
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=7)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out


def plot_e2(results: Path, out: Path) -> Path:
    plt = _mpl()
    rows = _rows(results / "e2.csv")
    variants = ["RA full", "- type attestation", "- use scope", "- consistency",
                "- sequential test", "- rate bound"]
    attacks = [("relabel", "Relabel"), ("bias8", "Bias +8 °C"),
               ("bias2.5", "Bias +2.5 °C"), ("ratefalse", "Rate falsif.")]
    fig, ax = plt.subplots(figsize=(3.4, 2.9))
    h = 0.19
    for k, (a, lab) in enumerate(attacks):
        vals = [float(next(r for r in rows if r["variant"] == v and r["attack"] == a)["unsafe"])
                for v in variants]
        ys = [i + (k - 1.5) * (h + 0.01) for i in range(len(variants))]
        ax.barh(ys, vals, h, color=PALETTE[a], label=lab)
    ax.set_yticks(range(len(variants)))
    ax.set_yticklabels([v.replace("- ", "− ") for v in variants], fontsize=7)
    ax.invert_yaxis()
    ax.set_xlabel("Unsafe decisions (%)")
    ax.grid(axis="x")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=6.5, loc="lower right")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out


def plot_e3(results: Path, out: Path) -> Path:
    plt = _mpl()
    rows = [r for r in _rows(results / "e3.csv") if r["inpainted_sd"] == "camera-like"]
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    labels = {"naive": "Arrival time,\nno types", "aligned": "Aligned,\nno types",
              "ra": "Aligned +\ntypes + conflict"}
    x = range(3)
    for j, (att, col) in enumerate((("none", "#257de0"), ("camera patch +3 m", "#f47230"))):
        rr = {r["fusion"]: r for r in rows if r["attack"] == att}
        vals = [float(rr[k]["unsafe"]) for k in ("naive", "aligned", "ra")]
        errs = [float(rr[k]["unsafe_sd"]) for k in ("naive", "aligned", "ra")]
        ax.bar([i + (j - 0.5) * 0.38 for i in x], vals, 0.36, yerr=errs, capsize=2,
               color=col, label="no attack" if att == "none" else "+3 m camera bias")
    ax.set_xticks(list(x))
    ax.set_xticklabels([labels[k] for k in ("naive", "aligned", "ra")], fontsize=7)
    ax.set_ylabel("Unsafe decisions (%)")
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=7)
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=300, bbox_inches="tight")
    plt.close(fig)
    return out
