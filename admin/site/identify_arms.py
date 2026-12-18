"""Which physical arm is on which CAN adapter: turn each arm's wrist by DEG with all six joints held
(admin/site/piper_wiggle.py, no drop), and keep every camera's picture from before and during the turn,
with a difference image, under state/arm_identify/<time>/<iface>/.

    python admin/site/identify_arms.py can0 can1 can2 can3 --deg 30
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from piper_wiggle import Piper  # noqa: E402

FRAMES = ROOT / 'state' / 'frames'


def snapshot(cams: list[str], dest: Path, tag: str) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for c in cams:
        src = FRAMES / f'{c}.jpg'
        if src.is_file():
            shutil.copy(src, dest / f'{c}.{tag}.jpg')


def diff(cams: list[str], dest: Path) -> dict:
    out = {}
    for c in cams:
        a, b = dest / f'{c}.before.jpg', dest / f'{c}.during.jpg'
        if not (a.is_file() and b.is_file()):
            continue
        ia, ib = Image.open(a).convert('L'), Image.open(b).convert('L')
        if ia.size != ib.size:
            continue
        d = np.asarray(ImageChops.difference(ia, ib), dtype=np.uint8)
        mask = d > 40
        Image.fromarray((mask * 255).astype(np.uint8)).save(dest / f'{c}.diff.png')
        if mask.sum():
            ys, xs = np.nonzero(mask)
            out[c] = {'changed_px': int(mask.sum()), 'centre_frac': [round(float(xs.mean()) / d.shape[1], 3),
                                                                     round(float(ys.mean()) / d.shape[0], 3)]}
        else:
            out[c] = {'changed_px': 0}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('ifaces', nargs='+')
    ap.add_argument('--deg', type=float, default=30.0)
    ap.add_argument('--cams', default=None, help='comma-separated camera names (default: every camera with a frame now)')
    a = ap.parse_args()
    cams = a.cams.split(',') if a.cams else sorted(p.stem for p in FRAMES.glob('*.jpg') if not p.stem.endswith('.analysis'))
    run_dir = ROOT / 'state' / 'arm_identify' / time.strftime('%Y%m%d-%H%M%S')
    report = {}
    for iface in a.ifaces:
        dest = run_dir / iface
        serial = (Path('/sys/class/net') / iface / 'device' / '..' / 'serial').resolve().read_text().strip()
        time.sleep(1.0)
        snapshot(cams, dest, 'before')
        arm = Piper(iface)
        timer = {}

        def take():
            def later():
                time.sleep(1.5)                     # cameras publish at 4 fps: wait for frames of the turned wrist
                snapshot(cams, dest, 'during')
            timer['t'] = threading.Thread(target=later, daemon=True)
            timer['t'].start()

        r = arm.turn_all(6, a.deg, on_turned=take, hold_turned_s=2.5)
        timer['t'].join()
        report[iface] = {'serial': serial, 'moved_deg': r.get('joint6_moved_deg'),
                         'back_off_deg': r.get('back_off_found_deg'),
                         'release_deg': r.get('moved_while_releasing_deg'), 'cameras': diff(cams, dest)}
        print(json.dumps({iface: report[iface]}), flush=True)
    (run_dir / 'report.json').write_text(json.dumps(report, indent=1))
    print(run_dir)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
