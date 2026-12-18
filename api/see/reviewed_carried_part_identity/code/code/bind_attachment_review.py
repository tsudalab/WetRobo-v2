"""Bind explicit no-slip and optional whole-silhouette review to image, 2026-10-18."""
import argparse,json,hashlib
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--observation',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
p.add_argument('--evidence',required=True);p.add_argument('--upright-polygon',type=Path)
p.add_argument('--payload-parts',type=Path,help='Explicitly reviewed normalized point/box identities of carried parts')
a=p.parse_args();report=json.loads((a.observation/'report.json').read_text())
row=dict(observation=str(a.observation),raw_sha256=hashlib.sha256((a.observation/'raw.png').read_bytes()).hexdigest(),
 rigid_attachment_visually_reviewed=True,evidence=a.evidence,frame_s=report['frame_s'])
if a.upright_polygon:
 from PIL import Image
 w,h=Image.open(a.observation/'raw.png').size
 if report['rotation_cw_deg']!=90:raise ValueError('This adapter expects reviewed 90-degree display rotation')
 points=json.loads(a.upright_polygon.read_text())
 row.update(includes_occluded_cap=True,raw_normalized_polygon=[[y/(w-1),(h-1-x)/(h-1)] for x,y in points])
if a.payload_parts:row.update(classification='visually_confirmed_attached_payload_parts',parts=json.loads(a.payload_parts.read_text()))
a.output.write_text(json.dumps(row,indent=2)+'\n')
