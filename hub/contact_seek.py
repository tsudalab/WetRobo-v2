"""Moved to the common tree on 2026-12-11: api/contact/contact_seek (a way of finding contact, so a unit:
docs/OPERATIONS.md, "What goes in hub/"). `from hub import contact_seek` still works: this is the unit itself."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hub import apitree  # noqa: E402

apitree.forward(__name__, "contact/contact_seek", "contact_seek")
