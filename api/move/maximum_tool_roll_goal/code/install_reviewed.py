"""Install only inspected hub API files with exact baseline checks, 2026-10-22.

No motion, profile or native executor mutation. A changed live file is refused;
the saved baseline and generated patch retain a reviewable rollback source.
"""
import argparse
import difflib
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
mode=p.add_mutually_exclusive_group()
mode.add_argument('--apply',action='store_true')
mode.add_argument('--emit-only',action='store_true',help='Regenerate archival patch without checking or changing live code')
a=p.parse_args()
root=Path(__file__).resolve().parent
paths=['hub/tool_roll.py','hub/motion.py','hub/clearance.py']
patch=[]
for path in paths:
    old=(root/'baseline'/path).read_bytes()
    new=(root/'proposed'/path).read_bytes()
    if not a.emit_only and (a.hub_root/path).read_bytes()!=old:
        raise RuntimeError('Live source changed; inspect before applying: '+path)
    compile(new,str(path),'exec')
    patch.extend(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),
                 fromfile='a/'+path,tofile='b/'+path))
(root/'api.patch').write_text(''.join(patch))
if a.apply:
    for path in paths:
        live=a.hub_root/path
        temporary=live.with_suffix('.fast-roll.tmp')
        temporary.write_bytes((root/'proposed'/path).read_bytes())
        temporary.replace(live)
print('Installed' if a.apply else 'Patch emitted; no live check or changes' if a.emit_only else 'Checked; no live changes')
