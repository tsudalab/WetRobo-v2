"""Offline child-process receipt tests; no arm access (2026-10-28)."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import reviewed_trial


def test_pre_receipt_failure_retains_child_diagnostic(monkeypatch, tmp_path):
    from hub import multiview
    views = {'snapshot': {'source': 'synthetic-observation'},
             'frames': [{'camera': 'test-camera'}]}
    monkeypatch.setattr(multiview, 'snapshot_all', lambda **kwargs: views)
    monkeypatch.setattr(reviewed_trial.subprocess, 'run', lambda *a, **kw:
                        SimpleNamespace(returncode=1, stdout='', stderr='missing executor'))
    config = dict(hub_root=str(tmp_path), arm='test-arm', camera='test-camera',
                  cameras=['test-camera'], duration_s=5)
    review = dict(observation='synthetic-observation', cameras=['test-camera'],
                  empty_gripper=True, free_rotation_region=True,
                  reviewer='offline test', notes='synthetic scene; no hardware')
    output = tmp_path / 'trial'
    result = reviewed_trial.run_trial(config, -30, output, lambda *args: review)
    assert result['status'] == 'failed'
    assert 'missing executor' in result['error']
    assert (output / 'motion.stderr.log').read_text() == 'missing executor'
    assert json.loads((output / 'report.json').read_text())['status'] == 'failed'
