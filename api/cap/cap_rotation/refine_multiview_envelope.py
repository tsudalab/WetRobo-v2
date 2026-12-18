"""Intersect a saved payload bound with reviewed multi-camera silhouettes.

Read-only, first trial 2026-10-22. Accepted camera transforms are unchanged;
all polygons must include the whole object and occluded parts. The result is a
visual hull hypothesis; subsequent carry adds metric padding and checks obstacles.
"""
import argparse,json,sys,hashlib
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','envelope','views','polygons','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'carry/flask_cycles'))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub import vision
from hub.motion import Arm
from validate_pose import _pose
from payload_visual_hull import silhouette_halfspaces,intersect_payload
r=json.loads(a.envelope.read_text());src=json.loads((Path(r['source_observation'])/'report.json').read_text())
arm=Arm(src['after']['arm']);pos,rot=_pose(arm,np.asarray(src['after']['q_rad']))
vertices=np.asarray(r['vertices_flange_local_m']);details={}
for camera,polygon in json.loads(a.polygons.read_text()).items():
    folder=a.views/camera;obs=json.loads((folder/'report.json').read_text())
    if max(abs(np.array(obs['after']['q_rad'])-src['after']['q_rad']))>.002:
        raise RuntimeError('Multi-view source pose mismatch')
    frame=np.load(folder/'frame.npz');b=vision.to_robot(camera,np.vstack([np.zeros(3),np.eye(3)]))
    spaces=silhouette_halfspaces(polygon,frame['intrinsics'],(b[1:]-b[0]).T,b[0],rot,pos)
    vertices,detail=intersect_payload(vertices,spaces)
    details[camera]={'raw_sha256':hashlib.sha256((folder/'raw.png').read_bytes()).hexdigest(),
                     'polygon_raw_px':polygon,'refinement':detail}
r.update(vertices_flange_local_m=vertices.tolist(),multiview_refinement=details,
         hypotheses='Whole-object reviewed image cones; accepted transforms and attachment unchanged; >=5mm padding required.')
a.output.write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps({'vertices':len(vertices),'details':{k:{n:v for n,v in x['refinement'].items() if 'volume' in n or 'dimensions' in n} for k,x in details.items()}},indent=2))
