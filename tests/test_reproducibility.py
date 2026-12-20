"""End-to-end check against the published checksums.

E3 runs in about a second and is always checked. E1 and E2 take about a
minute together; they run when ``RACA_FULL=1`` is set (as in CI).
"""
import os
from pathlib import Path

import pytest

from raca import runio
from raca.cli import main
from raca.experiments import calibration, e1_rate, e3_fusion
from raca.sim import receivers

FULL = os.environ.get("RACA_FULL") == "1"


def test_checksum_file_lists_all_experiments():
    assert set(runio.load_checksums()) == {"e1.csv", "e2.csv", "e3.csv"}


def test_e3_matches_published(tmp_path: Path):
    runio.write_csv(e3_fusion.run(report=lambda _: None), tmp_path / "e3.csv")
    assert runio.verify(tmp_path)["e3.csv"] == "ok"


@pytest.mark.skipif(not FULL, reason="set RACA_FULL=1 for the full reproduction")
def test_full_reproduction_cli(tmp_path: Path):
    assert main(["run", "all", "--out", str(tmp_path), "--quiet"]) == 0
    assert set(runio.verify(tmp_path).values()) == {"ok"}
    assert (tmp_path / "manifest.json").exists()


@pytest.mark.skipif(not FULL, reason="set RACA_FULL=1")
def test_wire_and_no_wire_paths_agree(tmp_path: Path):
    a = e1_rate.run(seeds=[101, 102], delays=(40,), use_wire=True, report=lambda _: None)
    b = e1_rate.run(seeds=[101, 102], delays=(40,), use_wire=False, report=lambda _: None)
    assert a == b


@pytest.mark.skipif(not FULL, reason="set RACA_FULL=1")
def test_calibration_reproduces_threshold():
    result = calibration.run(report=lambda _: None)
    assert result["threshold"] == receivers.THR


def test_custom_seed_parsing():
    from raca.cli import _seeds
    assert _seeds("1-3,7") == [1, 2, 3, 7]
    assert _seeds(None) is None


def test_verify_partial_and_empty(tmp_path: Path, capsys):
    assert main(["verify", "--out", str(tmp_path)]) == 1          # nothing run yet
    runio.write_csv(e3_fusion.run(report=lambda _: None), tmp_path / "e3.csv")
    assert main(["verify", "--out", str(tmp_path)]) == 0          # partial run is fine
    assert main(["verify", "--strict", "--out", str(tmp_path)]) == 1
    (tmp_path / "e3.csv").write_text("tampered\n")
    assert main(["verify", "--out", str(tmp_path)]) == 1
    assert "mismatch" in capsys.readouterr().out
