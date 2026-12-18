"""Compare two reviewed cap-center triangulations; first used 2026-10-23.

Reports displacement estimates and ray disagreement separately. It does not
claim that ray disagreement bounds physical error or identifies when slip occurred.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np


def compare(before,after,vertical):
    a=json.loads(Path(before).read_text());b=json.loads(Path(after).read_text())
    delta=np.asarray(b['point_robot_m'])-np.asarray(a['point_robot_m'])
    up=np.asarray(vertical,float);up/=np.linalg.norm(up)
    return dict(before=str(before),after=str(after),delta_robot_m=delta.tolist(),
        displacement_m=float(np.linalg.norm(delta)),height_delta_m=float(delta@up),
        horizontal_displacement_m=float(np.linalg.norm(delta-up*(delta@up))),
        before_ray_disagreement_m=max(a['ray_distance_m']),after_ray_disagreement_m=max(b['ray_distance_m']),
        limitation='Manual image correspondence and accepted calibration; not precise independent metrology. Includes intervening closures, not only loaded turns.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','arm','before','after','output'):p.add_argument('--'+key,required=True)
    a=p.parse_args();sys.path.insert(0,a.hub_root)
    from hub import registry
    arm=next(v for v in registry.arms() if v['name']==a.arm)
    r=compare(a.before,a.after,arm['frame']['vertical_m'])
    Path(a.output).write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))


if __name__=='__main__':main()
