"""Prepare/apply reviewed timed-grip public API with backups, checked 2026-10-12.

Filesystem only; never creates an Arm or commands hardware. Exact source match
and reviewed module SHA protect against concurrent changes and unreviewed edits.
"""
import argparse
import difflib
import hashlib
import json
from pathlib import Path


def sha(data):return hashlib.sha256(data).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--reviewed-sha',required=True)
    p.add_argument('--apply',action='store_true')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    module=Path(__file__).with_name('gripper_motion.py').read_bytes()
    if sha(module)!=a.reviewed_sha:raise RuntimeError('Reviewed implementation changed')
    motion_path=a.hub_root/'hub/motion.py';old=motion_path.read_bytes()
    old_header='    def grip(self, ratio: float, settle_s: float = 1.2) -> dict:\n        """0 closed, 1 open. Returns what the gripper actually did."""\n'
    new_header='''    def grip(self, ratio: float, settle_s: float = 1.2, *, duration_s: float | None = None) -> dict:
        """0 closed, 1 open; optional timed aperture ramp with guarded settling.

        duration_s controls the command ramp, not a guaranteed hardware travel
        time. settle_s is the subsequent feedback observation budget.
        """
        if duration_s is not None:
            from hub.gripper_motion import grip
            return grip(self, ratio, duration_s=duration_s, settle_s=settle_s)
'''
    if old.decode().count(old_header)!=1:raise RuntimeError('Public grip source changed or patch already applied')
    new=old.decode().replace(old_header,new_header).encode()
    compile(new,str(motion_path),'exec');compile(module,'gripper_motion.py','exec')
    (a.output/'baseline_motion.py').write_bytes(old)
    (a.output/'proposed_motion.py').write_bytes(new)
    diff=''.join(difflib.unified_diff(old.decode().splitlines(True),new.decode().splitlines(True),fromfile='a/hub/motion.py',tofile='b/hub/motion.py'))
    diff+=''.join(difflib.unified_diff([],module.decode().splitlines(True),fromfile='/dev/null',tofile='b/hub/gripper_motion.py'))
    (a.output/'code.patch').write_text(diff)
    destination=a.hub_root/'hub/gripper_motion.py'
    if a.apply:
        if destination.exists():raise RuntimeError('Existing shared gripper module; review before overwrite')
        if motion_path.read_bytes()!=old:raise RuntimeError('Concurrent public API change')
        destination.write_bytes(module)
        temp=motion_path.with_name('motion.py.timed-grip.tmp');temp.write_bytes(new);temp.replace(motion_path)
    report={'applied':a.apply,'hardware_motion':False,'module_sha256':sha(module),
            'before_motion_sha256':sha(old),'after_motion_sha256':sha(new),'patch':str(a.output/'code.patch')}
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))


if __name__=='__main__':main()
