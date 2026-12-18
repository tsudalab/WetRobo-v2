"""Project a reviewed ray at hypothesized heights into another camera, 2026-10-24.

Read-only correspondence aid, not calibration, support proof or motion authority.
Runtime accepted transforms and measured support points remain unchanged.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image, ImageDraw


def project_height_hypotheses(*, hub_root, arm, source, target, point,
                              support, support_keys, heights, output):
    sys.path.insert(0, str(hub_root))
    from hub import vision, registry, identity
    profile=json.loads((Path(hub_root)/'arms'/f'{arm}.json').read_text())
    up=np.asarray(profile['frame']['vertical_m'], float); up/=np.linalg.norm(up)
    measured=json.loads(Path(support).read_text())
    levels=[np.asarray(measured['selections'][k]['point_robot_m'])@up for k in support_keys]
    level=float(np.median(levels))
    if np.ptp(levels)>.01: raise ValueError('Selected support points do not agree within10mm')
    output=Path(output); output.mkdir(parents=True, exist_ok=False)
    frames={c:vision.snapshot(c) for c in (source,target)}
    if any(f.age_s>1 for f in frames.values()): raise ValueError('Fresh frames required')
    transforms={c:vision.to_robot(c,np.vstack([np.zeros(3),np.eye(3)])) for c in frames}
    f=frames[source]; uv=np.asarray(point)*[f.rgb.shape[1]-1,f.rgb.shape[0]-1]
    ray=np.array([(uv[0]-f.cx)/f.fx,(uv[1]-f.cy)/f.fy,1.])
    basis=transforms[source]; origin=basis[0]; direction=ray@(basis[1:]-origin)
    tf=frames[target]; basis=transforms[target]; rotation=(basis[1:]-basis[0]).T
    im=Image.fromarray(tf.rgb); draw=ImageDraw.Draw(im); rows=[]
    for height in heights:
        world=origin+direction*((level+height-origin@up)/(direction@up))
        camera=np.linalg.solve(rotation,world-basis[0])
        pixel=camera[:2]/camera[2]*[tf.fx,tf.fy]+[tf.cx,tf.cy]
        rows.append(dict(height_hypothesis_m=height,point_robot_m=world.tolist(),target_pixel=pixel.tolist()))
        x,y=pixel;draw.ellipse((x-3,y-3,x+3,y+3),outline='red',width=1)
        draw.text((x+5,y),f'{height*1000:.0f}mm',fill='red')
    for c,f in frames.items():Image.fromarray(f.rgb).save(output/f'{c}-raw.png')
    path=output/'hypotheses.png';im.save(path)
    name=f'height-hypotheses-{time.time_ns()}.png'
    im.save(registry.ROOT/'state/analysis'/identity.current_member()/name)
    result=dict(source=source,target=target,source_point=point,support=str(support),
        support_level_robot_m=level,support_spread_m=float(np.ptp(levels)),
        hypotheses=rows,frames={c:f.unix_s for c,f in frames.items()},
        image_url=f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}',
        motion_authorized=False,limitation='Height labels are hypotheses; select actual corresponding object point independently.')
    (output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root','arm','source','target','support','output'):p.add_argument('--'+key,required=True)
    p.add_argument('--point',nargs=2,type=float,required=True)
    p.add_argument('--support-keys',nargs='+',required=True)
    p.add_argument('--heights',nargs='+',type=float,required=True)
    print(json.dumps(project_height_hypotheses(**vars(p.parse_args())),indent=2))
