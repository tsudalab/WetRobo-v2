"""Read-only fresh RGB-D target/support audit; first checked 2026-10-16.

Selections are observation inputs, not replay coordinates. Uses hub calibration
and depth deprojection; saves raw evidence and reports depth spread without
claiming that transparent-object depth belongs to the object. No arm commands.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from PIL import Image, ImageDraw


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--camera', required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--selections', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub import vision
    f = vision.snapshot(a.camera)
    if f.age_s > 1:
        raise RuntimeError('Camera frame is stale')
    profile = json.loads((a.hub_root/'arms'/f'{a.arm}.json').read_text())
    cal = json.loads((a.hub_root/'registry/calibration'/f'{a.camera}.json').read_text())
    a.output.mkdir(parents=True, exist_ok=False)
    im = Image.fromarray(f.rgb)
    im.save(a.output/'raw.png')
    np.save(a.output/'depth.npy', f.depth)
    draw = ImageDraw.Draw(im)
    h,w = f.rgb.shape[:2]
    selections = json.loads(a.selections.read_text())
    results = {}
    for name, uv in selections.items():
        u,v = np.array(uv)*[w-1,h-1]
        row,col = vision.rgb_to_depth_index(f,u,v)
        patch = f.depth[max(0,row-1):row+2,max(0,col-1):col+2]
        pts = vision.point_at(f,u,v,window=0)
        camera = np.array([pts['point_m']])
        robot = vision.to_robot(a.camera,camera)[0]
        lo = np.array(profile['limits']['workspace_min_m'])
        hi = np.array(profile['limits']['workspace_max_m'])
        distance = np.linalg.norm(np.maximum(lo-robot,0)+np.maximum(robot-hi,0))
        results[name] = dict(normalized_uv=uv,point_camera_m=camera[0].tolist(),
            depth_patch_m=patch.tolist(),point_robot_m=robot.tolist(),
            distance_to_flange_workspace_m=float(distance),
            depth_identity='unverified; may be background or mixed pixels')
        draw.ellipse([u-5,v-5,u+5,v+5],outline='red',width=2)
        draw.text((u+7,v),name,fill='red')
    # Display rotation is supplied by broker metadata, never used in deprojection.
    meta = json.loads((a.hub_root/'state/frames'/f'{a.camera}.json').read_text())
    rotation = meta.get('display_rotated_cw_deg',0)
    im.rotate(-rotation,expand=True).save(a.output/'selections.png')
    result = dict(created_s=time.time(),frame_s=f.unix_s,camera=a.camera,
        selections=results,calibration=cal,profile=profile,motion_commanded=False)
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(results,indent=2))


if __name__ == '__main__':
    main()
