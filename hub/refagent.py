"""A stand-in agent, so the scheduler can be tested without spending a real session.

It takes the same prompt a coding agent would, ignores the words, and performs the
one motion the smoke task describes. That is enough to exercise everything around
it: the lease, the zero pose, the watcher, the end-state check and the verdict.
Point `--agent` at a real agent command for real work; this is for proving the
machinery, and it says so in the trial log.

    python3 hub/refagent.py "<prompt>"
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub.motion import Arm  # noqa: E402


def main() -> int:
    print("reference agent: performing the lift described by the smoke task")
    arm = Arm(os.environ.get("WETROBO_ARM", "arm1"))
    up = arm.move_by(dz=0.05)
    print(f"up: residual {up['residual_mm']} mm in {len(up['passes'])} pass(es)")
    arm.hold()
    down = arm.move_by(dz=-0.05)
    print(f"down: residual {down['residual_mm']} mm in {len(down['passes'])} pass(es)")
    arm.hold()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
