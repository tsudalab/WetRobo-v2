"""Bind caller-viewed exact contact blockers to fresh native views, 2026-10-13.

No semantics inferred and no actuator calls. Caller must inspect every point.
"""
import argparse,json,time
from pathlib import Path
from workflow import atomic_json
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--blockers',type=Path,required=True)
p.add_argument('--views',type=Path,required=True)
p.add_argument('--reason',required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args(); b=json.loads(a.blockers.read_text())
if a.output.exists():raise FileExistsError('Preserve previous review')
atomic_json(a.output,{'source_report':str(Path(b['source_report']).resolve()),
 'arrays_sha256':b['source_arrays_sha256'],
 'raw_pixels':[x['raw_uv'] for x in b['points']],
 'reviewed_views':str(a.views.resolve()),'reviewed_by':'Codex live image review',
 'reason':a.reason,'reviewed_at_s':time.time(),
 'classification':'caller_reviewed_attached_target_pixels',
 'diagnostic':str(a.blockers.resolve())})
