"""Moved to the common tree on 2026-12-11: api/move/routes (a way of moving, so a unit: docs/OPERATIONS.md,
"What goes in hub/"). `from hub import routes` and `python3 hub/routes.py` still work: this is the unit itself."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hub import apitree  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(apitree.unit_module("move/routes", "routes").main())
apitree.forward(__name__, "move/routes", "routes")
