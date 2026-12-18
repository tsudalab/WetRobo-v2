"""The same code as the copy kept with its skill.

This name is kept for the scripts here that import it; the code is one file, `move/review_empty_upward_retreat/code/clearance_retreat.py`."""
import importlib.util as _util
from pathlib import Path as _Path

_spec = _util.spec_from_file_location(__name__ + "_shared", _Path(__file__).resolve().parents[2] / "move/review_empty_upward_retreat/code/clearance_retreat.py")
_module = _util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
globals().update({k: v for k, v in vars(_module).items() if not k.startswith("__")})
