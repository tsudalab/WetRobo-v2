"""Convert explicitly reviewed upright robot boxes to native image coordinates.

First used 2026-10-19. Does not segment or move. Inspect subsequent SAM masks;
this conversion does not certify object identity or clearance.
"""
import argparse,json
from pathlib import Path
from PIL import Image
p=argparse.ArgumentParser(description=__doc__)
for name in ('observation','selection','output','hub-root'):p.add_argument('--'+name,type=Path,required=True)
a=p.parse_args();r=json.loads((a.observation/'report.json').read_text());w,h=Image.open(a.observation/'raw.png').size
if r['rotation_cw_deg']!=90:raise ValueError('Only reviewed CW90 images supported')
parts=[]
for part in json.loads(a.selection.read_text()):
 x0,y0,x1,y1=part['box'];x,y=part['point']
 parts.append(dict(box_norm=[y0/(w-1),(h-1-x1)/(h-1),y1/(w-1),(h-1-x0)/(h-1)],point_norm=[y/(w-1),(h-1-x)/(h-1)]))
a.output.write_text(json.dumps(dict(source_observation=str(a.observation),hub_root=str(a.hub_root),classification='visually_confirmed_attached_robot_part',parts=parts,reason='Explicit robot-only selections; retain microscope, flask and background gaps. Inspect generated masks before execution.'),indent=2)+'\n')
