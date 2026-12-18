"""Rank image-direction adjustment candidates without motion, checked 2026-10-17.

Inputs are current-image landmarks and predictions from the destination robot's
public pose planner. This module does not construct a controller, write robot
configuration, or authorize motion. Fresh native path checks remain necessary.
"""
import argparse
import json
import math
from pathlib import Path


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError('Expected finite numeric value')
    return float(value)


def signed_line_difference(a_deg, b_deg):
    """Signed a-b for unoriented lines, in [-90,90); endpoint reversal invariant."""
    return (_number(a_deg)-_number(b_deg)+90)%180-90


def line_direction(points):
    """Screen angle of two distinct corresponding physical landmarks."""
    if len(points)!=2 or any(len(p)!=2 for p in points):
        raise ValueError('Two x,y points required')
    (x0,y0),(x1,y1)=[[ _number(v) for v in p] for p in points]
    if math.hypot(x1-x0,y1-y0)<1e-6:raise ValueError('Distinct points required')
    return math.degrees(math.atan2(y1-y0,x1-x0))


def predicted_image_error(reference_line, observed_finger_line,
                          modeled_start_line, modeled_candidate_line):
    """Anchor model-predicted angle CHANGE to the observed finger direction.

    This avoids treating model silhouette agreement as measured alignment.
    It remains a hypothesis and must be checked in a post-motion real image.
    All four lines use the same image coordinate convention.
    """
    change=signed_line_difference(line_direction(modeled_candidate_line),line_direction(modeled_start_line))
    return signed_line_difference(line_direction(observed_finger_line)+change,line_direction(reference_line))


def _unit(vector):
    if len(vector)!=3:raise ValueError('Expected a three-dimensional axis')
    v=[_number(x) for x in vector];length=math.sqrt(sum(x*x for x in v))
    if length<1e-9:raise ValueError('Nonzero axis required')
    return [x/length for x in v]


def choose_pointing_candidate(candidates, *, down_axis, max_tilt_deg,
                              max_jaw_drift_m, tolerance_deg):
    """Choose the least tilted feasible candidate meeting an image-angle goal.

    Each candidate has id, tool_axis, predicted_image_error_deg, jaw_drift_m,
    pose_prediction_ok and joint_limits_ok. Those booleans come from the actual
    public pose predictor and verified runtime limits, not image judgment.
    If none meet the image goal, return the feasible candidate with least error
    as a correction hypothesis. No candidate means selected=None.
    """
    down=_unit(down_axis)
    tilt_limit=_number(max_tilt_deg);drift_limit=_number(max_jaw_drift_m)
    tolerance=_number(tolerance_deg)
    if not 0<=tilt_limit<=90 or drift_limit<0 or not 0<=tolerance<=90:
        raise ValueError('Invalid search tolerances')
    accepted=[];rejected=[];ids=set()
    for c in candidates:
        identifier=c['id']
        if not isinstance(identifier,str) or not identifier or identifier in ids:
            raise ValueError('Unique nonempty candidate ids required')
        ids.add(identifier)
        axis=_unit(c['tool_axis'])
        tilt=math.degrees(math.acos(max(-1,min(1,sum(x*y for x,y in zip(axis,down))))))
        error=abs(signed_line_difference(c['predicted_image_error_deg'],0))
        drift=_number(c['jaw_drift_m'])
        if drift<0:raise ValueError('Negative jaw drift')
        reasons=[]
        if c['pose_prediction_ok'] is not True:reasons.append('invalid_public_pose_prediction')
        if c['joint_limits_ok'] is not True:reasons.append('outside_verified_joint_bounds')
        if tilt>tilt_limit+1e-8:reasons.append('tilt_budget_exceeded')
        if drift>drift_limit:reasons.append('jaw_drift_budget_exceeded')
        if reasons:rejected.append(dict(id=identifier,reasons=reasons));continue
        accepted.append(dict(id=identifier,tool_axis=axis,tilt_deg=tilt,
            predicted_image_error_deg=error,jaw_drift_m=drift,
            predicted_within_tolerance=error<=tolerance))
    # Image-angle tolerance is task-specific, not an automatic success judgment.
    accepted.sort(key=lambda c:(not c['predicted_within_tolerance'],
        c['tilt_deg'] if c['predicted_within_tolerance'] else c['predicted_image_error_deg'],
        c['predicted_image_error_deg'] if c['predicted_within_tolerance'] else c['tilt_deg']))
    return dict(selected=accepted[0] if accepted else None,ranked=accepted,rejected=rejected,
        hardware_motion=False,motion_authorized=False,alignment_verified=False,
        next_step='Refresh image and measured pose, check the full native articulated path, then use the public motion adapter; review a new real-image overlay afterward.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();spec=json.loads(a.input.read_text())
    result=choose_pointing_candidate(**spec)
    with a.output.open('x') as out:json.dump(result,out,indent=2);out.write('\n')
    print(json.dumps(result['selected']))


if __name__=='__main__':main()
