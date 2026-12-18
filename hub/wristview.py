"""Moved to the common tree on 2026-12-11: api/see/wrist-views (a way of seeing, so a unit: docs/OPERATIONS.md,
"What goes in hub/"). `from hub import wristview` still works: this is the unit itself."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hub import apitree  # noqa: E402

apitree.forward(__name__, "see/wrist-views", "wristview")
