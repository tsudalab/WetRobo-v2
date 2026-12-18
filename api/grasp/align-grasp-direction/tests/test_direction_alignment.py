"""Offline angle/ranking invariants for the shared API; checked 2026-10-17."""
import math
from pathlib import Path
import sys

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from direction_alignment import predicted_image_error, choose_pointing_candidate


def line(deg):return [[0,0],[math.cos(math.radians(deg)),math.sin(math.radians(deg))]]


def candidate(name,tilt,error,**changes):
    c=dict(id=name,tool_axis=[math.sin(math.radians(tilt)),0,-math.cos(math.radians(tilt))],
        predicted_image_error_deg=error,jaw_drift_m=.001,pose_prediction_ok=True,joint_limits_ok=True)
    c.update(changes);return c


def choose(candidates,**kw):
    options=dict(down_axis=[0,0,-1],max_tilt_deg=20,max_jaw_drift_m=.002,tolerance_deg=3)
    options.update(kw);return choose_pointing_candidate(candidates,**options)


def test_predicted_change_is_anchored_to_observation():
    assert predicted_image_error(line(10),line(30),line(-40),line(-60))==pytest.approx(0)
    assert predicted_image_error(line(190),line(210),line(140),line(120))==pytest.approx(0)


def test_smallest_adequate_tilt_wins_over_numerically_perfect_large_tilt():
    r=choose([candidate('large',20,0),candidate('small',10,2),candidate('inadequate',5,6)])
    assert r['selected']['id']=='small'
    assert r['alignment_verified'] is False and r['motion_authorized'] is False


def test_no_goal_candidate_is_only_a_correction_hypothesis():
    r=choose([candidate('worse',5,8),candidate('better',10,4)])
    assert r['selected']['id']=='better'
    assert r['selected']['predicted_within_tolerance'] is False


@pytest.mark.parametrize('change',[
    {'pose_prediction_ok':False},{'joint_limits_ok':False},
    {'jaw_drift_m':.003},{'tool_axis':[1,0,0]}])
def test_infeasible_candidate_is_not_selected(change):
    r=choose([candidate('unsafe',10,0,**change)])
    assert r['selected'] is None and len(r['rejected'])==1


def test_runtime_down_need_not_be_negative_z():
    r=choose([candidate('down',0,1,tool_axis=[0,-1,-1])],down_axis=[0,-2,-2])
    assert r['selected']['tilt_deg']==pytest.approx(0,abs=1e-5)


@pytest.mark.parametrize('change',[
    {'predicted_image_error_deg':float('nan')},{'tool_axis':[0,0,0]},
    {'jaw_drift_m':-1},{'id':''}])
def test_invalid_geometry_rejected(change):
    with pytest.raises(ValueError):choose([candidate('x',10,1,**change)])
