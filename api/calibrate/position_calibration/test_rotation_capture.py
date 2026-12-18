"""Calibration probes delegate native level motion and remeasure settling."""
import json
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import numpy as np
from scipy.spatial.transform import Rotation

from move_capture import move_level_reference


def test_level_probe_keeps_flange_delta_and_runtime_level_objective(tmp_path, monkeypatch):
    reference = tmp_path/'reference.json'
    reference.write_text(json.dumps({'after': {'q_rad': [.3]}, 'tool_axis': [0, 1, 0]}))
    config = tmp_path/'level.json'
    config.write_text(json.dumps({'held_joints': [5], 'target_point': 'jaw',
                                 'point_offset_site_m': [0, 0, .12]}))
    robot = SimpleNamespace(q=lambda: np.array([.7]), ik=Mock(),
        _fk_pose=lambda q: SimpleNamespace(rotation=lambda: Rotation.identity()))
    motion = ModuleType('hub.motion')
    motion.Arm = lambda name: robot
    monkeypatch.setitem(sys.modules, 'hub.motion', motion)
    adapter = ModuleType('move_reviewed')
    adapter.move_path_and_capture = Mock(return_value={'status': 'planned', 'motion_commanded': False})
    monkeypatch.setitem(sys.modules, 'move_reviewed', adapter)
    observer = ModuleType('empirical_motion')
    observer.capture = Mock(side_effect=AssertionError('Read-only probe must not capture after motion'))
    monkeypatch.setitem(sys.modules, 'empirical_motion', observer)
    args = SimpleNamespace(hub_root=tmp_path, arm='destination', camera='rgb',
        rotation_reference=None, level_reference=reference, level_config=config,
        output=tmp_path/'move', delta=[.03, 0, 0], execute=False,
        observation_output=tmp_path/'pose')
    move_level_reference(args)
    options = adapter.move_path_and_capture.call_args.kwargs
    assert options['level_closing'] == {'held_joints': [5]}
    assert options['tool_axis'] == [0, 1, 0]
    assert 'tool_rotations' not in options
    assert options['waypoint_deltas'] == [[.03, 0, 0]]
    assert json.loads(config.read_text())['target_point'] == 'jaw'


def test_collection_refresh_retains_prior_sample_and_commands_no_motion(tmp_path):
    from collect_empirical import refresh_collection_observation
    previous = {'camera': 'rgb', 'after': {'q_rad': [0.1]}}
    robot = SimpleNamespace(name='destination')
    def capture(args):
        assert args.arm == 'destination' and args.camera == 'rgb'
        args.output.mkdir()
        (args.output/'report.json').write_text(json.dumps(
            {'camera': 'rgb', 'after': {'q_rad': [0.104]}, 'motion_commanded': False}))
    measured = refresh_collection_observation(robot,previous,hub_root=tmp_path,
        output=tmp_path/'refresh',capture_api=capture)
    assert measured['after']['q_rad'] == [0.104]
    assert measured['motion_commanded'] is False
    assert previous['after']['q_rad'] == [0.1]
