"""How much room is left on the disk the hub writes to.

This machine's disk reached 100% once already — a single test clone of the kit was
enough — and when it is full nothing works: state files, the lease database, the
archive staging, even reading a command's output. Everything that writes a lot
asks here first, and the monitor shows the number to everyone.
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

WARN_GB = 5.0        # the monitor turns red
REPLAY_MIN_GB = 3.0  # the scheduler will not start a replay below this
STAGE_MIN_GB = 2.0   # the shipper skips a staging pass below this


def free_gb(path: Path = ROOT) -> float:
    return shutil.disk_usage(path).free / 1e9
