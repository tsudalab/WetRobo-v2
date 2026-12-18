"""Run the existing goal contracts against the new source, not its archive."""
import pytest
import test_fast_roll as current
import test_angle_goal as prior
from test_angle_target_legacy import world

# Preserve pytest parametrization while rebinding the implementation under test.
for name in dir(prior):
    if name.startswith('test_'):
        globals()[name] = getattr(prior, name)


@pytest.fixture(autouse=True)
def current_implementation(monkeypatch):
    monkeypatch.setattr(prior, 'roll', current.roll)
