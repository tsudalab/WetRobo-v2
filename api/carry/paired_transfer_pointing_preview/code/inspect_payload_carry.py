"""Render exact saved carry-hull blockers and rejection video, 2026-10-22.

Read-only: no exclusion or motion. The convex hull is an uncertain object
envelope; geometric overlap is not a claim of actual contact.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
from scipy.spatial import ConvexHull
from PIL import Image,ImageDraw
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--report',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub import registry,identity,refusal_video
r=json.loads(a.report.read_text());d=np.load(a.report.parent/'payload.npz')
world=d['payload_world'];cloud=d['cloud'];required=r['payload']['required_margin_m']
bad=np.flatnonzero(d['payload_distances']<required)
i=int(bad[0]) if len(bad) else int(np.argmin(d['payload_distances']))
hull=ConvexHull(world[i]);gaps=np.max(cloud@hull.equations[:,:3].T+hull.equations[:,3],axis=1)
near=np.flatnonzero(gaps<required);point=cloud[int(np.argmin(gaps))]
t=d['transform'];fx,fy,cx,cy=d['intrinsics']
def project(points):
    points=(points-t[:3,3])@np.linalg.inv(t[:3,:3]).T
    return np.c_[fx*points[:,0]/points[:,2]+cx,fy*points[:,1]/points[:,2]+cy]
uv=project(cloud[near]);pic=Image.fromarray(d['rgb']);draw=ImageDraw.Draw(pic)
for u,v in uv:draw.ellipse((u-2,v-2,u+2,v+2),outline='red')
corners=project(world[i]);boundary=ConvexHull(corners);vs=[tuple(x) for x in corners[boundary.vertices]]
draw.line(vs+[vs[0]],fill='cyan',width=2)
obs=json.loads((a.report.parent/'observation/report.json').read_text())
pic=pic.rotate(-obs['rotation_cw_deg'],expand=True)
name=a.report.parent.name+'-payload-blockers.png';pic.save(a.report.parent/name)
member=identity.current_member();pic.save(registry.ROOT/'state/analysis'/member/name)
result={'first_blocked_sample':i,'raw_uv':uv.tolist(),'near_count':len(near),'point_robot_m':point.tolist(),
        'image_url':f'{registry.MONITOR_URL}/analysis/{member}/{name}'}
if len(bad):
    up=json.loads((a.hub_root/'arms'/f"{obs['after']['arm']}.json").read_text())['frame']['vertical_m']
    segment={'segment':i,'min_clearance_m':float(d['payload_distances'][i]),'closest_obstacle_m':point.tolist()}
    result['refusal_evidence']=refusal_video.save(dict(model=world[0]-d['origins'][0],models_world=world[:i+1],
        cloud=cloud,start=d['origins'][0],waypoints=d['origins'][:i+1],rgb=d['rgb'],transform=t,up=up,
        intrinsics=d['intrinsics'].tolist(),camera=obs['camera'],frame_unix_s=r['audit']['frame_unix_s'],created_unix_s=time.time(),
        samples=[segment],result={'segments':[segment],'margin_m':required},
        model_note='Conservative carried-object hull, not tool mesh; exact archived rejected sample, no motion.'),
        registry.ROOT/'state/analysis',member,registry.MONITOR_URL)
(a.report.parent/'payload-blockers.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps({k:v for k,v in result.items() if k!='raw_uv'},indent=2))
