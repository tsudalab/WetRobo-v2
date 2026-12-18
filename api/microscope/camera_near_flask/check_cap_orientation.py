"""Audit cap-up orientation through native predicted poses, first used 2026-10-18.

The cap axis is a measured/reviewed direction in the supported source frame.
Rigid attachment is a hypothesis, to be rechecked in fresh images after moves.
This does not certify collisions, support, or actual motion tracking.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np


def cap_elevation_deg(rotation, source_rotation, cap_axis, up):
    axis=rotation@source_rotation.T@cap_axis
    return float(np.degrees(np.arcsin(np.clip(axis@up,-1,1))))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','paired','placements','output'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--minimum-elevation-deg',type=float,default=10)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
    from validate_pose import _pose,nominal_commands
    arm=Arm(a.arm);up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    paired=json.loads(a.paired.read_text());placements=json.loads(a.placements.read_text())
    result=dict(cap_axis_source_robot=up.tolist(),axis_status='Upright cap-neck direction hypothesis, requires fresh visual review',
        minimum_elevation_deg=a.minimum_elevation_deg,motion_commanded=False,candidates=[])
    for index,c in enumerate(placements['candidates']):
        sp=paired['candidates'][c['source_index']]['source_plan'];plan=c['plan']
        sr=_pose(arm,np.array(sp['nominal_terminal_q']))[1]
        q,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
        # All generated 30 Hz setpoints, not endpoints alone.
        elevations=[cap_elevation_deg(_pose(arm,v)[1],sr,up,up) for v in q]
        row=dict(index=index,source_index=c['source_index'],minimum_elevation_deg=min(elevations),
            final_elevation_deg=elevations[-1],accepted=min(elevations)>=a.minimum_elevation_deg,
            samples=len(q),body_center_margin_m=c['body_center_margin_m'])
        result['candidates'].append(row)
    result['accepted_count']=sum(r['accepted'] for r in result['candidates'])
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
