"""Offline checks for the read-only held/grid handoff; no arm connection."""
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('green_reset8_runner', Path(__file__).with_name('run.py'))
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def test_handoff_references_both_actual_lower_reports(tmp_path, monkeypatch):
    calls = []
    def lower(cfg, phase, out, dry):
        assert dry is True
        calls.append(phase)
        report = out / ('phase/report.json' if phase == 'reviewed_held' else 'grid.json')
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text('{}')
    monkeypatch.setattr(runner.previous, 'run', lower)
    runner.run({'arm': 'test'}, 'held_grid', tmp_path, False)
    handoff = json.loads((tmp_path / 'report.json').read_text())
    assert set(calls) == {'reviewed_held', 'grid'}
    assert all(Path(path).is_file() for path in handoff.values())


def test_lower_failure_does_not_publish_success_handoff(tmp_path, monkeypatch):
    def lower(*args):
        raise RuntimeError('camera unavailable')
    monkeypatch.setattr(runner.previous, 'run', lower)
    with pytest.raises(RuntimeError, match='camera unavailable'):
        runner.run({}, 'held_grid', tmp_path, False)
    assert not (tmp_path / 'report.json').exists()
