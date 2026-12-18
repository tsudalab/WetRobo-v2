"""Prepare/apply additive public downward helpers; checked 2026-10-17.

Filesystem only. Preserve the exact baseline and refuse a concurrent edit.
The helpers reuse public motion, with no profile or actuator changes.
"""
import argparse
import difflib
import hashlib
import json
from pathlib import Path

METHODS = '''    def down_axis(self) -> np.ndarray:
        """Unit downward direction from this arm's registered vertical; no motion.

        Missing, malformed, or zero vertical is refused rather than assuming -z.
        The profile is the runtime snapshot loaded by this Arm instance.
        """
        try:
            up = np.array(self.profile["frame"]["vertical_m"], dtype=float, copy=True)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("A finite nonzero frame.vertical_m vector is required") from exc
        if up.shape != (3,) or not np.all(np.isfinite(up)):
            raise ValueError("frame.vertical_m must contain three finite numbers")
        scale = float(np.max(np.abs(up)))
        if scale == 0.0:
            raise ValueError("frame.vertical_m must be nonzero")
        up /= scale
        return -up / np.linalg.norm(up)

    def move_to_down(self, xyz, **kw) -> dict:
        """Move to a flange position in robot-frame metres, pointing straight down.

        Uses move_to's guards, tolerances, feedback and return fields unchanged.
        xyz is the flange target, not the jaw or object position. Check the full
        approach and tool sweep first. This sets pointing, not axial wrist roll;
        inspect tool_axis_error_deg as well as the Cartesian residual.
        """
        if "tool_axis" in kw:
            raise ValueError("move_to_down fixes tool_axis; use move_to for another direction")
        return self.move_to(xyz, tool_axis=self.down_axis(), **kw)

    def point_down(self, **kw) -> dict:
        """Point straight down at the current flange target; the jaws sweep an arc.

        Uses move_to_down with point_tool's default 4 mm flange tolerance.
        Caller options may override that tolerance. Axial roll is separate.
        Inspect free space before turning; this does not hold the jaw point fixed.
        """
        axis = self.down_axis()
        if "tool_axis" in kw:
            raise ValueError("point_down fixes tool_axis; use point_tool for another direction")
        kw.setdefault("tolerance_m", 0.004)
        return self.move_to(self.ee(), tool_axis=axis, **kw)

'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    target = args.hub_root / 'hub/motion.py'
    if args.apply:
        baseline = (args.output / 'baseline_motion.py').read_bytes()
        proposed = (args.output / 'proposed_motion.py').read_bytes()
        record = json.loads((args.output / 'report.json').read_text())
        if sha(proposed) != record['after_sha256'] or sha(baseline) != record['before_sha256']:
            raise RuntimeError('Prepared files changed; prepare and test again')
        if target.read_bytes() != baseline:
            raise RuntimeError('Shared source changed; rebase and test before applying')
        compile(proposed, str(target), 'exec')
        temp = target.with_name('motion.py.tool-down.tmp')
        with temp.open('xb') as stream:
            stream.write(proposed)
        temp.replace(target)
        record['applied'] = True
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        baseline = target.read_bytes()
        anchor = '    def point_tool(self, axis, **kw) -> dict:\n'
        if baseline.decode().count(anchor) != 1 or '    def point_down(' in baseline.decode():
            raise RuntimeError('Unexpected source or helpers already installed')
        proposed = baseline.decode().replace(anchor, METHODS + anchor).encode()
        compile(proposed, str(target), 'exec')
        (args.output / 'baseline_motion.py').write_bytes(baseline)
        (args.output / 'proposed_motion.py').write_bytes(proposed)
        patch = ''.join(difflib.unified_diff(baseline.decode().splitlines(True),
                        proposed.decode().splitlines(True),
                        fromfile='a/hub/motion.py', tofile='b/hub/motion.py'))
        (args.output / 'code.patch').write_text(patch)
        record = dict(applied=False, hardware_motion=False, before_sha256=sha(baseline),
                      after_sha256=sha(proposed))
    (args.output / 'report.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(record))


if __name__ == '__main__':
    main()
