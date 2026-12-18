"""Small loaded-pose drift handling; simulated encoders, 2026-10-22."""
from types import SimpleNamespace
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from test_angle_goal import GoalArm
from test_angle_target_legacy import roll, world


POLICY = dict(held_joint_rad=float(np.radians(1)), jaw_position_m=.004,
              full_orientation_deg=1., review='Reviewed supported cap, small settling')


class LoadedArm(GoalArm):
    def _fk_pose(self, q):
        self.last_fk = np.array(q).copy()
        r = Rotation.from_euler('x', q[0])*Rotation.from_euler('z', q[5])
        return SimpleNamespace(rotation=lambda:r,
            translation=lambda:np.array([.1*q[0], 0., .5]))


def test_small_drift_continues_with_fresh_geometry_and_original_hold_target(world):
    arm = LoadedArm(); arm.other_drift = .01
    result = roll.roll_tool_by(arm, 30, 'side', precision_policy=POLICY)
    assert result['reached'] and result['achieved_angle_deg'] == pytest.approx(30)
    assert len(result['scene_refreshes']) == len(arm.streams)-1
    assert all(r['reason']=='reviewed_small_pose_drift' for r in result['scene_refreshes'])
    assert all(q[0]==0 for q in arm.streams)  # No per-step drift baseline reset.
    assert result['segments'][-1]['jaw_error_m'] > .001


def test_same_small_drift_still_fails_default_precision(world):
    arm=LoadedArm(); arm.other_drift=.01
    with pytest.raises(roll.ToolRollRefused):
        roll.roll_tool_by(arm,30,'side')
    assert len(arm.streams)==1


def test_accumulating_drift_is_bounded_against_original_pose(world):
    class Accumulating(LoadedArm):
        def _stream(self,target,duration):
            previous=self.actual[0]
            result=super()._stream(target,duration)
            self.actual[0]=previous+.01
            return result
    arm=Accumulating()
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm,30,'side',precision_policy=POLICY)
    assert 'held_joint_drift' in caught.value.report['failed_criteria']
    assert len(arm.streams)==2 and arm.holds==1


def test_relaxed_precision_does_not_retry_native_guard_fault(world):
    arm=LoadedArm(); arm.guard_failure=RuntimeError('tracking stop')
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm,30,'side',precision_policy=POLICY)
    assert caught.value.report['failed_criteria']==['guarded_stream_failed']
    assert len(arm.streams)==1


def test_unsettled_segment_holds_without_dispatching_again(world):
    class Unsettled(LoadedArm):
        def _wait_still(self, **kwargs):return False
    arm=Unsettled()
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm,30,'side',precision_policy=POLICY)
    assert caught.value.report['failed_criteria']==['segment_pose_not_settled']
    assert len(arm.streams)==1 and arm.holds==1


def test_fresh_geometry_refusal_stops_before_next_segment(world,monkeypatch):
    arm=LoadedArm(); arm.other_drift=.01
    original=roll._sweep
    def sweep(*args,**kwargs):
        result=original(*args,**kwargs)
        if arm.streams: result['ok']=False
        return result
    monkeypatch.setattr(roll,'_sweep',sweep)
    with pytest.raises(roll.ToolRollRefused) as caught:
        roll.roll_tool_by(arm,30,'side',precision_policy=POLICY)
    assert caught.value.report['failed_criteria']==['fresh_rotational_sweep_refused']
    assert len(arm.streams)==1


def test_smaller_planning_margin_needs_review_and_still_checks_geometry(world):
    arm=LoadedArm()
    with pytest.raises(ValueError):roll.roll_tool_by(arm,10,'side',margin_m=.01)
    assert not arm.streams
    result=roll.roll_tool_by(arm,10,'side',margin_m=.01,margin_review='Reviewed close tool-self surface')
    assert result['reached'] and result['plan']['sweep']['margin_m']==.01
    assert world['captures']>0


@pytest.mark.parametrize('margin',[0,.004,float('nan')])
def test_margin_review_cannot_remove_geometric_buffer(world,margin):
    arm=LoadedArm()
    with pytest.raises(ValueError):
        roll.roll_tool_by(arm,10,'side',margin_m=margin,margin_review='reviewed')
    assert not arm.streams


@pytest.mark.parametrize('changes',[{'held_joint_rad':.1},{'jaw_position_m':.01},
    {'full_orientation_deg':float('nan')},{'review':''},{'unknown':1}])
def test_bad_policy_refuses_before_motion(world,changes):
    arm=LoadedArm()
    with pytest.raises(ValueError):
        roll.roll_tool_by(arm,30,'side',precision_policy={**POLICY,**changes})
    assert not arm.streams


def test_reviewed_two_degree_ceiling_is_explicit():
    policy=roll._precision_policy(dict(held_joint_rad=float(np.radians(2)),
        jaw_position_m=.008,full_orientation_deg=2.,review='Freshly reviewed loaded settling'))
    assert policy['full_orientation_deg']==2.
    with pytest.raises(ValueError):
        roll._precision_policy({**policy,'held_joint_rad':float(np.radians(2.01))})
