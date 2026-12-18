"""Package deployed geometry fixes relative to the previous video patch, 2026-10-10.

The shared checkout already contains the user's earlier video-reporting change.
Reconstruct that pre-change clearance source from the committed workspace patch
so this review patch contains only the geometry repair and its calibration caller.
Does not alter the shared checkout or any robot configuration.
"""
import difflib
from pathlib import Path
import subprocess
import tempfile

root = Path('/home/user/src/google/wetrobo-hub')
workspace = Path(__file__).resolve().parents[2]
previous_patch = subprocess.run(['git', '-C', str(workspace), 'show',
                                 'HEAD:system/path_refusal_video/hub.patch'],
                                check=True, capture_output=True, text=True).stdout
chunks = []
with tempfile.TemporaryDirectory() as temporary:
    baseline = Path(temporary)
    (baseline / 'hub').mkdir()
    for name in ('hub/clearance.py', 'hub/monitor.py', 'hub/calibrate.py'):
        original = subprocess.run(['git', '-C', str(root), 'show', 'HEAD:' + name],
                                  check=True, capture_output=True, text=True).stdout
        (baseline / name).write_text(original)
    subprocess.run(['git', 'apply', '--unsafe-paths', '-'], cwd=baseline,
                   input=previous_patch, check=True, text=True, capture_output=True)
    for name in ('hub/clearance.py', 'hub/calibrate.py'):
        chunks.extend(difflib.unified_diff((baseline / name).read_text().splitlines(True),
                                          (root / name).read_text().splitlines(True),
                                          fromfile='a/' + name, tofile='b/' + name))
Path(__file__).with_name('hub.patch').write_text(''.join(chunks))
