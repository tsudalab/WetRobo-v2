"""Export a reviewed search candidate for fresh public preflight; no motion.

2026-10-20: schema adapter for search_empty_retreat.py and move_reviewed.py.
Saved geometry is never execution authority; the latter replans and rechecks.
"""
import argparse
import json
from pathlib import Path

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--source', type=Path, required=True)
p.add_argument('--index', type=int, required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
rows = [r for r in json.loads(a.source.read_text()) if r['candidate_index'] == a.index]
if len(rows) != 1 or not rows[0]['hover_plan']['valid']:
    raise ValueError('Exactly one valid reviewed candidate required')
plan = rows[0]['hover_plan']
with a.output.open('x') as f:
    json.dump(dict(source=str(a.source), index=a.index, plan=plan,
                   tool_axis=plan['tool_axis'], motion_commanded=False), f, indent=2)
    f.write('\n')
