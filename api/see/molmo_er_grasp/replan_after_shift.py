"""Record a new measured goal after target displacement, checked 2026-10-12.

Read-only. Creates a geometric intent requiring a lift before lateral travel;
never dispatches it. A native tracking fault remains a blocker, and fresh pose,
target orientation, geometry and controller readiness must be checked on resume.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from lift_route import sha


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--shift-report',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    from hub import clearance
    obs=json.loads(a.observation.read_text());candidate=json.loads(a.candidate.read_text())
    measured=json.loads(a.shift_report.read_text());target=measured['target']
    if candidate['observation_sha256']!=sha(a.observation):raise RuntimeError('Candidate observation mismatch')
    if not target['shift_m']>target['replan_threshold_m']:raise RuntimeError('No threshold-exceeding shift')
    if not 0<=time.time()-target['frame_unix_s']<300:raise RuntimeError('Target measurement aged out')
    arm=Arm(obs['arm'])
    if np.max(abs(arm.q()-measured['after']['q_rad']))>.0015:raise RuntimeError('Arm moved after shift measurement')
    jaw=np.array(clearance.jaw_point(arm)['jaw_point_m'])
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    goal=np.array(target['target_m'])+candidate['jaw_true_up_offset_m']*up
    lift=jaw+.05*up
    hover=goal+up*max(.05,float((lift-goal)@up))
    report={'kind':'new_measured_target_intent_after_displacement','hardware_motion':False,
      'dispatch_eligible':False,'old_candidate':str(a.candidate),'shift_report':str(a.shift_report),
      'measured_shift_m':target['shift_m'],'repeatability_allowance_m':target['repeatability_allowance_m'],
      'old_goal_m':next(w['robot_jaw_xyz_m'] for w in candidate['waypoints'] if w['model_waypoint']['phase']=='grasp'),
      'new_goal_m':goal.tolist(),'jaw_up_offset_m':candidate['jaw_true_up_offset_m'],
      'proposed_jaw_intent':[{'phase':phase,'robot_m':point.tolist()} for phase,point in [('measured_start',jaw),('retreat',lift),('translate_above_target',hover),('descend',goal)]],
      'blocking_condition':'native_no_tracking_response_requires_controller_diagnosis',
      'resume_requirements':['fresh target position and orientation','verified controller response','public pose feasibility and full path checks'],
      'before':arm.state()}
    a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))


if __name__=='__main__':main()
