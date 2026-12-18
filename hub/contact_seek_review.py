"""Moved to the common tree on 2026-12-11: api/contact/contact_seek/reviewed_scene.py, of which this was a copy
(installed by that unit's install.py). `from hub import contact_seek_review` still works: this is the unit's module."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from hub import apitree  # noqa: E402

apitree.forward(__name__, "contact/contact_seek", "reviewed_scene")
