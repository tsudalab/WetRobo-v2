"""No-arm integration test of measured targets and runtime-vertical hover routes."""
import sys
from types import ModuleType, SimpleNamespace

import numpy as np
from scipy.spatial.transform import Rotation

import prepare_approach as approach


def test_hover_uses_destination_vertical_and_keeps_measurement_separate(tmp_path, monkeypatch):
    def module(name, **attributes):
        value = ModuleType(name)
        value.__dict__.update(attributes)
        monkeypatch.setitem(sys.modules, name, value)
        return value

    pose = SimpleNamespace(translation=lambda: np.zeros(3), rotation=lambda: Rotation.identity())
    robot = SimpleNamespace(profile={'frame': {'vertical_m': [0., 3., 4.]}},
                            ee=lambda: [0., 0., 0.], q=lambda: [0.], _fk_pose=lambda q: pose)
    measured = np.array([.3, .1, .2])
    geometry = module('hub.clearance',
        grasp_target=lambda arm, point: {'tool_axis': [1., 0., 0.],
                                        'ee_target_m': (point-[.1, 0., 0.]).tolist()},
        link6_pose=lambda arm: (np.eye(3), np.zeros(3)))
    module('hub', clearance=geometry)
    module('hub.motion', Arm=lambda name: robot)
    module('hub.rt')
    module('hub.rt.right_joint_motion', waypoint_commands=lambda *args, **kwargs: [])
    module('hub.multiview', snapshot_all=lambda **kwargs: {
        'frames': [{'camera': 'destination_camera', 'observation': 'unused'}]})
    module('hub.pointing', level_closing_settings=lambda arm, options: dict(
        options, point_offset_site_m=[.1, 0., 0.]))
    module('measure_scene', measure_scene=lambda **kwargs: {
        'selections': {'sample': {'point_robot_m': measured.tolist()}}})
    planned = {}

    def inspect(*args, **kwargs):
        planned.update(kwargs)
        return {'plan': {'valid': True}}

    monkeypatch.setattr(approach, 'inspect_route', inspect)
    config = tmp_path/'level.json'
    config.write_text('{}')
    result = approach.prepare_approach(hub_root=tmp_path, arm_name='other_arm',
        camera='destination_camera', points=tmp_path/'points.json', target='sample',
        table_point=[.2, .4], output=tmp_path/'run', retreat_m=.1, standoff_m=0.,
        duration_s=4., rate_hz=30., level_config=config, hover_m=.06)

    np.testing.assert_allclose(result['measured_target_m'], measured)
    np.testing.assert_allclose(result['approach_point_m'], measured+[0., .036, .048])
    np.testing.assert_allclose(planned['waypoints'][-1], measured+[0., .036, .048])
    assert result['requested_hover_m'] == .06
    assert 'execution' not in result
