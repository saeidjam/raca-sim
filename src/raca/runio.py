"""Result files, run manifest, and checksum verification."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional

import raca

CHECKSUM_FILE = Path(__file__).resolve().parent / "checksums.sha256"


def write_csv(rows: List[Dict], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_commit() -> Optional[str]:
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                             cwd=Path(__file__).resolve().parent, timeout=5)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def write_manifest(outdir: Path, files: Iterable[Path], extra: Optional[Dict] = None) -> Path:
    """Record environment, versions, and output hashes next to the results."""
    manifest = {
        "package": "raca-sim",
        "version": raca.__version__,
        "git_commit": _git_commit(),
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": sys.version.split()[0],
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "outputs": {p.name: sha256(p) for p in files if p.exists()},
    }
    if extra:
        manifest.update(extra)
    path = outdir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return path


def load_checksums(path: Path = CHECKSUM_FILE) -> Dict[str, str]:
    expected = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        digest, name = line.split(maxsplit=1)
        expected[name.strip()] = digest
    return expected


def verify(outdir: Path, path: Path = CHECKSUM_FILE) -> Dict[str, str]:
    """Compare result files with the published checksums.

    Returns a mapping ``file -> status`` with status ``ok``, ``mismatch`` or
    ``missing``.
    """
    status = {}
    for name, digest in load_checksums(path).items():
        f = outdir / name
        if not f.exists():
            status[name] = "missing"
        else:
            status[name] = "ok" if sha256(f) == digest else "mismatch"
    return status


def env_summary() -> str:
    return f"raca-sim {raca.__version__} | Python {sys.version.split()[0]} | {platform.platform()}"


def ensure_dir(p: str) -> Path:
    path = Path(p)
    path.mkdir(parents=True, exist_ok=True)
    return path


__all__ = ["write_csv", "sha256", "write_manifest", "load_checksums", "verify",
           "env_summary", "ensure_dir", "CHECKSUM_FILE"]
_ = os  # keep import for downstream users patching paths
