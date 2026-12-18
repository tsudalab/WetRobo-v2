"""Drive an arm from zero toward its home pose a fraction at a time, keeping every camera's picture at
each step, so a person (or Claude) can look for clearance before going further.

    python admin/site/home_check.py arm3 --to 0.25            # acquire (the hub folds it to zero), go 25 %
    python admin/site/home_check.py arm3 --to 0.5             # same lease, on to 50 %
    python admin/site/home_check.py arm3 --zero --release     # back to zero, give the arm back

Joint 6 is left where it is (pose_preserve_joints). The hub's guards stop a move that meets a load;
that stop is reported, and the arm is left where the guard left it. Pictures: state/home_check/<arm>/.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from hub import motion, registry  # noqa: E402

TOKENS = Path.home() / '.wetrobo' / 'tokens' / 'operator'


def token(arm: str, purpose: str) -> str:
    path = TOKENS / f'{arm}.token'
    status = json.loads((ROOT / 'state' / f'{arm}.json').read_text())
    if not (status.get('lease') and path.is_file()):
        subprocess.run([sys.executable, str(ROOT / 'hub' / 'cli.py'), 'acquire', arm, '--purpose', purpose], check=True)
    return path.read_text().strip()


def snap(cams: list[str], dest: Path, tag: str) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    for c in cams:
        src = ROOT / 'state' / 'frames' / f'{c}.jpg'
        if src.is_file():
            shutil.copy(src, dest / f'{tag}.{c}.jpg')


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('arm')
    ap.add_argument('--to', type=float, help='fraction of the way from zero to home (0..1)')
    ap.add_argument('--zero', action='store_true', help='fold back to zero')
    ap.add_argument('--release', action='store_true')
    ap.add_argument('--cams', default=None, help='comma-separated camera names (default: every camera with a frame now)')
    ap.add_argument('--duration-s', type=float, default=4.0)
    ap.add_argument('--j1-deg', type=float, default=None,
                    help='with --to: joint 1 (base yaw) this many degrees from its home angle; a turn of the whole '
                         'arm about the vertical, for finding which way home should face (operator 2026-11-24: the '
                         'gripper should run left-right in the front view)')
    ap.add_argument('--j6-deg', type=float, default=None,
                    help='with --to: joint 6 (wrist roll) at this angle, degrees - for levelling the jaws by eye from '
                         'a camera that sees the gripper face-on (front, for the left table)')
    a = ap.parse_args()
    profile = {p['name']: p for p in registry.arms()}[a.arm]
    arm = motion.Arm(a.arm, token(a.arm, 'clearance check of the shared home pose, a quarter at a time (operator asked, away)'))
    dest = ROOT / 'state' / 'home_check' / a.arm
    cams = a.cams.split(',') if a.cams else sorted(
        p.stem for p in (ROOT / 'state' / 'frames').glob('*.jpg') if not p.stem.endswith('.analysis'))
    out = {'arm': a.arm}
    if a.to is not None:
        zero, home = np.asarray(profile['zero_q_rad'], float), np.asarray(profile['home_q_rad'], float)
        q = np.asarray(arm.q(), float)
        target = zero + a.to * (home - zero)
        home_preserve = profile.get('home_preserve_joints', profile.get('pose_preserve_joints', []))
        for j in profile.get('pose_preserve_joints', []):
            # a joint zero leaves alone but home sets (the wrist): straight to its home angle
            target[j] = q[j] if j in home_preserve else home[j]
        if a.j1_deg is not None:
            target[0] = home[0] + np.radians(a.j1_deg)
        if a.j6_deg is not None:
            target[5] = np.radians(a.j6_deg)
        try:
            out['move'] = {k: v for k, v in arm.move_joints_to(target, a.duration_s).items() if k not in ('log',)}
        except Exception as exc:  # noqa: BLE001 - a guard stop is the answer, reported
            out['stopped'] = f'{type(exc).__name__}: {str(exc)[:300]}'
        time.sleep(1.5)
        snap(cams, dest, f'{int(round(a.to * 100)):03d}' + (f'_j1{a.j1_deg:+.0f}' if a.j1_deg is not None else '')
             + (f'_j6{a.j6_deg:+.0f}' if a.j6_deg is not None else ''))
        q2 = np.asarray(arm.q(), float)
        out['fraction'] = a.to
        out['off_target_deg'] = [round(float(np.degrees(x)), 2) for x in (q2 - target)]
        out['torque_Nm'] = [round(float(x), 2) for x in arm.torque()] if hasattr(arm, 'torque') else None
    if a.zero:
        out['zero'] = {k: v for k, v in arm.to_zero().items() if k != 'zero'}
        time.sleep(1.0)
        snap(cams, dest, 'zero')
    if a.release:
        subprocess.run([sys.executable, str(ROOT / 'hub' / 'cli.py'), 'release', a.arm], check=False)
    print(json.dumps(out, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
