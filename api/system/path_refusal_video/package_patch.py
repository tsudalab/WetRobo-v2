"""Save the deployed observability changes as a reviewable workspace patch, 2026-10-10."""
import difflib
from pathlib import Path
import subprocess

root = Path('/home/user/src/google/wetrobo-hub')
chunks = []
for name in ('hub/clearance.py', 'hub/monitor.py', 'hub/refusal_video.py'):
    old = subprocess.run(['git', '-C', str(root), 'show', 'HEAD:'+name], capture_output=True, text=True)
    chunks.extend(difflib.unified_diff(old.stdout.splitlines(True), (root/name).read_text().splitlines(True),
                                     fromfile='a/'+name if old.returncode == 0 else '/dev/null', tofile='b/'+name))
Path(__file__).with_name('hub.patch').write_text(''.join(chunks))
