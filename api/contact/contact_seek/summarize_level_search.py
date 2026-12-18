"""Summarize frozen pointing candidates, checked 2026-10-12; never moves arm."""
import argparse
import json
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('report',type=Path)
a=p.parse_args()
r=json.loads(a.report.read_text())
for case in r['cases']:
    rows=[c for c in case.get('candidates',[]) if c['pose']['valid']]
    rows.sort(key=lambda c:c['closing_axis_tilt_from_support_deg'])
    print(json.dumps({'relative_roll':case['hypothetical_relative_roll_deg'],
        'lowest_tilt_candidates':[{k:c[k] for k in ('label','requested_tool_axis','jaw_error_m',
        'support_plane_alignment_deg','closing_axis_tilt_from_support_deg')} for c in rows[:8]]},indent=2))
