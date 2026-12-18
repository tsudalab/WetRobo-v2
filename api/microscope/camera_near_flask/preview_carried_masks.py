"""Preview pose-bound carried and robot masks through native cloud construction, 2026-10-18. No motion."""
import argparse,json,sys
from pathlib import Path
from contextlib import ExitStack
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','review','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--self-review',type=Path);a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'calibrate/position_calibration'))
from hub.motion import Arm
from hub import clearance
from reviewed_payload_parts import reviewed_payload_parts
from reviewed_self import reviewed_self
spec=json.loads(a.review.read_text());obs=json.loads((Path(spec['observation'])/'report.json').read_text());arm=Arm(obs['after']['arm'])
a.output.mkdir(parents=True,exist_ok=False)
with ExitStack() as stack:
 stack.enter_context(reviewed_payload_parts(arm,obs['camera'],a.review,a.output/'parts'))
 if a.self_review:stack.enter_context(reviewed_self(arm,obs['camera'],a.self_review,a.output/'self'))
 cloud=clearance.obstacles(arm,obs['camera'],list(spec['parts']))
print(json.dumps(dict(retained_cloud_points=len(cloud['points']),motion_commanded=False)))
