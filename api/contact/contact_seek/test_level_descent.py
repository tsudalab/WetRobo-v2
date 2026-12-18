"""Offline composition checks for existing contact seek's level option, 2026-11-07."""
from types import SimpleNamespace
import numpy as np
import pytest
from hub import contact_seek, pointing


@pytest.mark.parametrize('offset', [None, [0, 0, .12]])
def test_level_descent_calls_native_plan_with_current_offset(monkeypatch, offset):
    settings = {'spacing_m': .01}
    if offset is not None:
        settings['point_offset_site_m'] = offset
    monkeypatch.setattr(pointing, 'level_closing_settings', lambda arm, value: settings)
    calls = []
    expected = {'valid': True, 'stages': [{'q': [1]*6}, {'q': [2]*6}]}
    class Arm:
        def q(self):
            return np.arange(6)
        def _fk_pose(self, q):
            assert np.array_equal(q, np.arange(6))
            return SimpleNamespace(rotation=lambda: SimpleNamespace(as_matrix=lambda: np.eye(3)))
        def plan_path(self, targets, **kwargs):
            calls.append((targets, kwargs))
            return expected
    result = contact_seek.level_descent_path(Arm(), [1, 2, 3], {})
    assert result is expected
    assert np.allclose(calls[0][0], [[1, 2, 3 + (.12 if offset else 0)]])
    assert calls[0][1]['level_closing'] is settings


def test_native_plan_failure_preserves_receipt(monkeypatch):
    monkeypatch.setattr(pointing, 'level_closing_settings', lambda arm, value: {})
    receipt = {'valid': False, 'reason': 'native solver diagnostic'}
    arm = SimpleNamespace(plan_path=lambda *a, **kw: receipt)
    with pytest.raises(contact_seek.ContactSeekRefused) as error:
        contact_seek.level_descent_path(arm, [1, 2, 3], {})
    assert error.value.report is receipt
