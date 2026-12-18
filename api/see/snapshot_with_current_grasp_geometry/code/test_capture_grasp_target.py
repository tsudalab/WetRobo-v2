"""Offline coverage for snapshot/current-grasp composition, 2026-11-07."""
import json
from pathlib import Path

import pytest
import capture_views as api


@pytest.mark.parametrize('failed', [False, True])
def test_capture_then_current_grasp_target_preserves_evidence(tmp_path, monkeypatch, failed):
    calls = []
    def capture(**kwargs):
        calls.append(('capture', kwargs['arm']))
        Path(kwargs['output']).mkdir()
        return dict(stationary=True, after={'gripper_ratio': .4},
                    snapshot={'url': 'fresh-image'}, frames=[{'frame_unix_s': 10}])
    def geometry(hub_root, arm):
        calls.append(('geometry', arm))
        if failed:
            raise RuntimeError('unavailable current geometry')
        return dict(state={'gripper_ratio': .4}, geometry={'jaw_point_m': [1, 2, 3]}, observed_at_s=11)
    monkeypatch.setattr(api, 'capture_views', capture)
    monkeypatch.setattr(api, '_current_grasp_target', geometry)
    result = api.capture_and_grasp_target(hub_root=tmp_path, output=tmp_path/'views', arm='other-arm')
    assert calls == [('capture', 'other-arm'), ('geometry', 'other-arm')]
    assert result['snapshot']['url'] == 'fresh-image'
    assert result['capture']['after']['gripper_ratio'] == .4
    assert result['motion_commanded'] is False
    assert result['status'] == ('geometry_error' if failed else 'needs_image_review')
    assert json.loads(Path(result['receipt']).read_text()) == result
