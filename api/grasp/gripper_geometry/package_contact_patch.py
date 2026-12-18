"""Package the authorized tabletop-contact change after geometry fixes, 2026-10-10."""
import difflib
from pathlib import Path
import subprocess
import tempfile

root = Path('/home/user/src/google/wetrobo-hub')
workspace = Path(__file__).resolve().parents[2]
previous_video = subprocess.run(['git', '-C', str(workspace), 'show',
                                'HEAD:system/path_refusal_video/hub.patch'],
                               check=True, capture_output=True, text=True).stdout
previous_geometry = Path(__file__).with_name('hub.patch').read_text()
chunks = []
with tempfile.TemporaryDirectory() as temporary:
    baseline = Path(temporary)
    (baseline / 'hub').mkdir()
    for name in ('hub/clearance.py', 'hub/monitor.py', 'hub/calibrate.py', 'hub/motion.py'):
        original = subprocess.run(['git', '-C', str(root), 'show', 'HEAD:' + name],
                                  check=True, capture_output=True, text=True).stdout
        (baseline / name).write_text(original)
    for prior in (previous_video, previous_geometry):
        subprocess.run(['git', 'apply', '--unsafe-paths', '-'], cwd=baseline,
                       input=prior, check=True, text=True, capture_output=True)
    for name in ('hub/clearance.py', 'hub/motion.py', 'hub/contact_load.py'):
        old = (baseline / name).read_text() if (baseline / name).exists() else ''
        chunks.extend(difflib.unified_diff(old.splitlines(True), (root / name).read_text().splitlines(True),
                                          fromfile='a/' + name if old else '/dev/null', tofile='b/' + name))
Path(__file__).with_name('table_contact.patch').write_text(''.join(chunks))
