"""Export valid cap reach hypotheses for paired flat-pose prediction, 2026-10-19.

Read-only report conversion. Does not certify grasp, route, or broad-face support.
"""
import argparse,json
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--reach',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--max-closing-tilt',type=float,default=20)
a=p.parse_args();data=json.loads(a.reach.read_text())
rows=[x for x in data['candidates'] if x['plan']['valid'] and x['closing_axis_tilt_deg']<=a.max_closing_tilt]
rows.sort(key=lambda x:x['closing_axis_tilt_deg'])
a.output.write_text(json.dumps(dict(source=str(a.reach),candidates=[dict(axis=x['axis'],source_plan=x['plan']) for x in rows],motion_commanded=False),indent=2)+'\n')
print('Selected valid cap-pose hypotheses:',len(rows))
