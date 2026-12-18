"""Export only the attachment monitor additions from the live hub, 2026-10-22.

Preserves unrelated motion changes. Produces a conventional reviewable diff and
does not install, stage or execute robot code.
"""
import argparse,difflib
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args();after=(a.hub_root/'hub/motion.py').read_text()
start=after.index('    @contextlib.contextmanager\n    def attached_payload(')
end=after.index('    @contextlib.contextmanager\n    def tabletop_contact(',start)
before=after[:start]+after[end:]
start=before.index("        attachment_guard=getattr(self,'_attachment_guard',None)")
end=before.index('        settled = self._wait_still()',start)
before=before[:start]+before[end:]
a.output.write_text(''.join(difflib.unified_diff(before.splitlines(True),after.splitlines(True),fromfile='a/hub/motion.py',tofile='b/hub/motion.py')))
