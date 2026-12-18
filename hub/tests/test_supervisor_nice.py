"""Background children run niced; arm children do not (partnerlab, 2026-11-07)."""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import supervisor


def run_child(key, tmp_path):
    log = tmp_path / f"{key.replace(':', '_')}.log"
    child = supervisor.Child(key, [sys.executable, "-c", "import os; print(os.nice(0))"], log)
    child.pidfile = tmp_path / "pid.json"
    child.start(); child.proc.wait(timeout=10)
    return int(log.read_text().split()[-1]) - os.nice(0)


def test_background_child_is_niced(tmp_path):
    assert run_child("camd:side", tmp_path) == supervisor.BACKGROUND_NICE
    assert run_child("monitor", tmp_path) == supervisor.BACKGROUND_NICE


def test_arm_child_keeps_priority(tmp_path):
    assert run_child("so101-api:arm1", tmp_path) == 0
    assert run_child("coned:arm1", tmp_path) == 0
