"""Serialize an explicitly inspected self-depth pixel list, checked 2026-10-12.

Requires the operator/agent to inspect the published blocker overlay first.
This command never infers semantics, removes points, or commands hardware.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--blockers',type=Path,required=True)
p.add_argument('--confirmed-self-pixel-count',type=int,required=True)
p.add_argument('--review-note',required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args()
b=json.loads(a.blockers.read_text())
if a.confirmed_self_pixel_count!=len(b['raw_uv']) or a.confirmed_self_pixel_count<=0:
    raise ValueError('Explicitly inspected point count must match')
source=Path(b['source_report']).resolve()
r=json.loads(source.read_text())
arrays=Path(r['sweep']['evidence']['arrays_path'])
a.output.write_text(json.dumps({'source_report':str(source),
    'arrays_sha256':hashlib.sha256(arrays.read_bytes()).hexdigest(),
    'raw_pixels':b['raw_uv'],'classification':'visually_reviewed_phantom_or_robot_self_depth',
    'review_note':a.review_note,'reviewed_unix_s':time.time(),
    'blocker_overlay':b['url'],'hardware_motion':False},indent=2)+'\n')
print(a.output)
