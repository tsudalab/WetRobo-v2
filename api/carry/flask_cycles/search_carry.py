"""Read-only runtime search for nearby horizontal Cartesian carry directions.

Created 2026-10-13. Does not execute or approve collision clearance. Compares
first public move_to plans with current tool pointing explicitly constrained.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from validate_pose import plan_pose
    arm=Arm(a.arm,token='');q=arm.q();ee=arm.ee();up=np.asarray(arm.profile['frame']['vertical_m']);up=up/np.linalg.norm(up)
    seed=np.eye(3)[np.argmin(abs(up))];x=seed-up*(seed@up);x/=np.linalg.norm(x);y=np.cross(up,x)
    axis=arm.tool_axis();rows=[]
    for angle in np.arange(0,360,45):
        d=x*np.cos(np.radians(angle))+y*np.sin(np.radians(angle))
        plan=plan_pose(arm,ee+.05*d,axis)
        rows.append({'direction':d.tolist(),'plan':plan})
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps({'before':arm.state(),'axis':list(axis),'candidates':rows,'motion':False},indent=2)+'\n')
    print(json.dumps([{'direction':r['direction'],'valid':r['plan']['valid'],'reasons':r['plan']['reasons'],
                      'segments':r['plan']['nominal_segments'],'residuals':r['plan']['residuals']} for r in rows]))


if __name__=='__main__':main()
