"""Recovery receipt and dry-run regressions; no robot access, 2026-10-24."""
import json
import sys
import types
from contextlib import nullcontext
from unittest.mock import Mock
import numpy as np
import pytest
from recover_empty import recover_empty, outcome_status, withdrawal_delta


def test_withdrawal_uses_measured_axis():
    np.testing.assert_allclose(withdrawal_delta([0, 0, -2], .06), [0, 0, .06])
    np.testing.assert_allclose(withdrawal_delta([1, 0, 0], .03), [-.03, 0, 0])


def test_native_contact_cannot_be_reported_as_completed():
    assert outcome_status({'result': {'contacts': [{}], 'stopped_by_contact': False}}) == 'contact_detected'
    assert outcome_status({'result': {'within_tolerance': False}}) == 'goal_unconfirmed'


@pytest.mark.parametrize('dry_run', [True, False])
@pytest.mark.parametrize('bounds_margin', [None, .2])
def test_dry_run_and_no_retry_on_failure(tmp_path, monkeypatch, dry_run, bounds_margin):
    robot = Mock()
    robot.name = 'test_arm'
    robot.state.return_value = {'arm': robot.name}
    robot.tool_axis.return_value = [0, 0, -1]
    robot.down_axis.return_value = [0, 0, -1]
    robot.ee.return_value = np.zeros(3)
    robot.tabletop_contact.return_value = nullcontext(Mock(report=lambda: {}))
    robot.move_by.side_effect = RuntimeError('tracking fault')
    robot.recover_joint_bounds.return_value = {'recovered':False}
    hub = types.ModuleType('hub')
    hub.identity = Mock()
    hub.leases = Mock()
    motion = types.ModuleType('hub.motion')
    motion.Arm = Mock(return_value=robot)
    multiview = types.ModuleType('hub.multiview')
    multiview.snapshot_all = Mock(return_value={'stationary': True})
    for name, module in [('hub', hub), ('hub.motion', motion), ('hub.multiview', multiview)]:
        monkeypatch.setitem(sys.modules, name, module)
    observation = tmp_path/'observation'
    observation.mkdir()
    (observation/'report.json').write_text(json.dumps({'after': {'arm': robot.name}}))
    result = recover_empty(hub_root=tmp_path, observation=observation,
        output=tmp_path/'run', review='mock reviewed empty hand',
        retreat_along_tool_m=.06 if bounds_margin is None else None,
        bounds_margin_rad=bounds_margin, dry_run=dry_run)
    if dry_run:
        robot.move_by.assert_not_called()
        robot.recover_joint_bounds.assert_not_called()
        robot.hold.assert_not_called()
        hub.leases.renew.assert_not_called()
        assert result['status'] == 'dry_run'
    else:
        if bounds_margin is None:
            robot.move_by.assert_called_once_with(dx=0., dy=0., dz=.06, passes=1)
            assert result['status'] == 'motion_error'
        else:
            robot.move_by.assert_not_called()
            robot.recover_joint_bounds.assert_called_once_with(margin_rad=.2)
            assert result['status'] == 'goal_unconfirmed'
        robot.hold.assert_called_once()
        assert multiview.snapshot_all.call_count == 2
