"""Measure target displacement after contact without motion, checked 2026-10-12.

Reuses two fresh SAM observations and the preceding observation's calibrated
height plane so a changed table fit cannot masquerade as object displacement.
Writes rejected segmentation evidence too. Does not acquire or command the arm.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from execute_route import observe_target


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--point',type=float,nargs=2,required=True)
    p.add_argument('--negative-point',type=float,nargs=2)
    p.add_argument('--previous-measurement',type=Path,help='Optional same-source measurement for incremental displacement')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root));a.output.mkdir(parents=True,exist_ok=False)
    from hub.motion import Arm
    obs=json.loads((a.run_dir/'observation.json').read_text());arm=Arm(obs['arm'])
    report={'hardware_motion':False,'before':arm.state()}
    try:
        report['target']=observe_target(arm,obs['camera'],obs,a.output,a.point,a.negative_point)
        if a.previous_measurement:
            previous=json.loads(a.previous_measurement.read_text())['target']
            delta=np.array(report['target']['target_m'])-previous['target_m']
            up=np.array(obs['profile']['frame']['vertical_m']);up/=np.linalg.norm(up)
            planar=delta-up*(delta@up)
            report['incremental_displacement']={'previous_report':str(a.previous_measurement),
                'delta_robot_m':delta.tolist(),'in_support_plane_m':float(np.linalg.norm(planar)),
                'pair_repeatability_allowance_m':(previous['paired_difference_m']+report['target']['paired_difference_m'])/2,
                'assumption':'Same object part and source height/calibration plane; occlusion or changed orientation can bias mask centre.'}
    except Exception as exc:report['error']=str(exc)
    report['after']=arm.state();(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))


if __name__=='__main__':main()
