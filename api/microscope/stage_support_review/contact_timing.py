"""The contact-timing evaluation of contact/contact_timing_verification, used unchanged by the stage support review.

This name is kept for the scripts here that import it; the code is one file, `contact/contact_timing_verification/contact_timing.py`."""
import importlib.util as _util
from pathlib import Path as _Path

_spec = _util.spec_from_file_location(__name__ + "_shared", _Path(__file__).resolve().parents[2] / "contact/contact_timing_verification/contact_timing.py")
_module = _util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
globals().update({k: v for k, v in vars(_module).items() if not k.startswith("__")})
