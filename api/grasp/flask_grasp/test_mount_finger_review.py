"""Aperture evidence handoff must never issue another motion on render failure."""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from calibrate_mount_run import render_finger_reviews


def test_existing_renderer_receives_each_camera_without_retry(tmp_path, monkeypatch):
    calls = []
    def render(argv):
        calls.append(argv)
        if argv[argv.index('--camera')+1] == 'side':
            raise RuntimeError('incomplete native frames')
    monkeypatch.setitem(sys.modules, 'review_fingers', types.SimpleNamespace(main=render))
    report = {'cameras': {'head': {'data': str(tmp_path/'head.npz')},
                          'side': {'data': str(tmp_path/'side.npz')}}}
    boxes = {'head': [.4,.5,.8,.8], 'side': [.4,.1,.7,.4]}
    result = render_finger_reviews(report, hub_root=tmp_path, output=tmp_path, review_boxes=boxes)
    assert len(calls) == 2
    assert calls[0][1] == str(tmp_path/'head.json')
    assert result['head']['source'] == str(tmp_path/'head.npz')
    assert result['head']['status'] == 'rendered'
    assert result['side']['status'] == 'error'
    assert 'incomplete native frames' in result['side']['error']
