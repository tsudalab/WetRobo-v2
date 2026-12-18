"""Compare reviewed body-axis image lines with gravity in registered cameras.

Created 2026-10-22. No depth or matching landmark heights are needed: each line
back-projects to a direction plane. Manual axis choice remains a hypothesis.
Never commands motion or edits calibration. Use actual support imagery separately.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','views','lines','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub import vision,registry,identity
views=json.loads((a.views/'report.json').read_text())
profile=json.loads((a.hub_root/'arms'/f"{views['after']['arm']}.json").read_text())
up=np.asarray(profile['frame']['vertical_m']);up/=np.linalg.norm(up)
lines=json.loads(a.lines.read_text())
if len(lines)<2 or not views.get('stationary'):raise ValueError('Two registered camera lines and stationary snapshot required')
rows={};normals=[];a.output.mkdir(parents=True,exist_ok=False)
for camera,points in lines.items():
    folder=a.views/camera;f=np.load(folder/'frame.npz');obs=json.loads((folder/'report.json').read_text())
    b=vision.to_robot(camera,np.vstack([np.zeros(3),np.eye(3)]));rot=(b[1:]-b[0]).T
    fx,fy,cx,cy=f['intrinsics'];xy=np.asarray(points,float)
    if xy.shape!=(2,2) or not np.isfinite(xy).all() or np.linalg.norm(xy[1]-xy[0])<10:
        raise ValueError('Two finite raw-image points at least10pixels apart required')
    h,w=f['rgb'].shape[:2]
    if np.any(xy<0) or np.any(xy>np.array([w-1,h-1])):raise ValueError('Line outside source image')
    rays=np.c_[(xy[:,0]-cx)/fx,(xy[:,1]-cy)/fy,np.ones(2)]
    normal=rot@np.cross(*rays);normal/=np.linalg.norm(normal);normals.append(normal)
    centre=xy.mean(axis=0);uc=np.linalg.solve(rot,up)
    expected=np.array([fx*uc[0]-(centre[0]-cx)*uc[2],fy*uc[1]-(centre[1]-cy)*uc[2]])
    actual=xy[1]-xy[0];actual/=np.linalg.norm(actual);expected/=np.linalg.norm(expected)
    error=float(np.degrees(np.arccos(np.clip(abs(actual@expected),-1,1))))
    image=Image.fromarray(f['rgb']);draw=ImageDraw.Draw(image)
    draw.line([tuple(xy[0]),tuple(xy[1])],fill='red',width=3)
    draw.line([tuple(centre-65*expected),tuple(centre+65*expected)],fill='cyan',width=2)
    draw.text((8,8),f'Body(red) vs gravity(cyan): {error:.1f} deg',fill='red')
    image=image.rotate(-obs['rotation_cw_deg'],expand=True)
    name=f'{a.output.name}-{camera}-vertical.png';image.save(a.output/name)
    published=registry.ROOT/'state/analysis'/identity.current_member();image.save(published/name)
    rows[camera]=dict(image_angle_error_deg=error,raw_points=points,url=f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{name}')
_,singular,vh=np.linalg.svd(np.asarray(normals));direction=vh[-1]
if singular[1]<.01:raise ValueError('Camera direction planes nearly parallel; body axis unresolved')
if direction@up<0:direction=-direction
report=dict(views=rows,axis_robot_hypothesis=direction.tolist(),
    upright_error_hypothesis_deg=float(np.degrees(np.arccos(np.clip(direction@up,-1,1)))),
    constraint_singular_values=singular.tolist(),source=str(a.views),motion_commanded=False,
    limitation='Manually reviewed projected body lines, not metric landmark triangulation or support proof')
(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
