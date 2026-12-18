"""Read-only post-freeze aperture stability, not grasp proof; 2026-10-13.

Uses elapsed time and multiple fresh RPC reads. Does not close further, reopen,
hold or move. A caller still reviews the flask and proves grasp by an actual lift.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True);p.add_argument('--camera',required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False);sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from finish_grasp import capture
    arm=Arm(a.arm,token='');rows=[];start=time.monotonic()
    while time.monotonic()-start<2:
        rows.append({'elapsed_s':time.monotonic()-start,'state':arm.state()});time.sleep(.05)
    values=np.array([r['state']['gripper_ratio'] for r in rows]);qs=np.array([r['state']['q_rad'] for r in rows])
    result={'before':rows[0]['state'],'after':rows[-1]['state'],'samples':rows,
      'aperture_range_ratio':float(np.ptp(values)),'maximum_joint_range_rad':float(np.ptp(qs,axis=0).max()),
      'elapsed_observed_s':rows[-1]['elapsed_s']-rows[0]['elapsed_s'],
      'stable_nonempty_candidate':bool(np.ptp(values)<=.003 and values.min()>arm.profile['gripper']['empty_closed_ratio']+.05 and np.ptp(qs,axis=0).max()<=.0015),
      'image_after':capture(a.camera,a.output,'post-freeze-hold'),'hardware_commands':False}
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({k:v for k,v in result.items() if k!='samples'}))


if __name__=='__main__':main()
