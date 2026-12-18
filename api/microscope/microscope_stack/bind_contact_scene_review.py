"""Bind explicitly inspected table/target pixels to one contact plan, 2026-10-17.

The caller classifies each numbered blocker on the published original-image
overlay. This serializer performs no segmentation, motion or automatic waiver.
Native contact_seek_review validates hashes, pose, freshness and the full sweep.
"""
import argparse
import json
from pathlib import Path
import time

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--blockers',type=Path,required=True)
p.add_argument('--views',type=Path,required=True)
p.add_argument('--table',type=int,nargs='*',default=[])
p.add_argument('--target',type=int,nargs='*',default=[])
p.add_argument('--reason',required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args();b=json.loads(a.blockers.read_text())
ids=a.table+a.target
if not ids or len(ids)!=len(set(ids)):raise ValueError('Unique explicitly classified point ids required')
points={v['number']:v for v in b['points']}
if not set(ids)<=set(points):raise ValueError('Unknown point id')
review=dict(source_report=str(Path(b.get('review_source_report',b['source_report'])).resolve()),
    arrays_sha256=b['source_arrays_sha256'],raw_pixels=[points[i]['raw_uv'] for i in ids],
    reviewed_views=str(a.views.resolve()),reviewed_by='Codex actual-image review',
    reviewed_at_s=time.time(),classification='Explicit table/target contact pixel review',
    numbered_classes={'visible_table':a.table,'contact_authorized_target':a.target},
    reason=a.reason,diagnostic=str(a.blockers.resolve()),hardware_motion=False)
with a.output.open('x') as f:json.dump(review,f,indent=2);f.write('\n')
print(a.output)
