"""Build reviewable tool-roll hub patch; never writes into the shared hub.

Created 2026-10-12. Keeps exact source snapshots and extends refusal rendering
only when callers supply rotating world-space mesh snapshots. Ordinary path
rendering remains on its original branch. No robot/camera imports or commands.
"""
import argparse
import difflib
from pathlib import Path


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Shared source changed: expected unique anchor '+old[:60])
    return text.replace(old,new,1)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True);a=p.parse_args()
    root=Path(__file__).resolve().parent;out=root/'proposed/hub';out.mkdir(parents=True,exist_ok=True)
    before=root/'baseline/hub';before.mkdir(parents=True,exist_ok=True)
    sources={name:(a.hub_root/'hub'/name).read_text() for name in ('motion.py','refusal_video.py')}
    for name,text in sources.items():(before/name).write_text(text)
    motion=replace_once(sources['motion.py'],'    def move_to(self, xyz, tolerance_m: float = 0.0015, passes: int = 5,',
        '    def plan_tool_roll(self, angle_deg, camera, **options):\n'
        '        """Check a mounted-z roll without movement; requires driven joint 6."""\n'
        '        from hub.tool_roll import plan_tool_roll\n'
        '        return plan_tool_roll(self, angle_deg, camera, **options)\n\n'
        '    def roll_tool(self, angle_deg, camera, **options):\n'
        '        """Roll while preserving jaw position through the guarded public adapter."""\n'
        '        from hub.tool_roll import roll_tool\n'
        '        return roll_tool(self, angle_deg, camera, **options)\n\n'
        '    def move_to(self, xyz, tolerance_m: float = 0.0015, passes: int = 5,')
    renderer=sources['refusal_video.py']
    renderer=replace_once(renderer,"('model', 'cloud', 'start', 'waypoints', 'rgb', 'transform', 'up')", "('model', 'cloud', 'start', 'waypoints', 'rgb', 'transform', 'up', 'models_world')")
    renderer=replace_once(renderer,"    bad = b['result']['segments'][-1]", "    rotations = np.asarray(b['models_world'], float) if 'models_world' in b else None\n    if rotations is not None and (rotations.ndim != 3 or rotations.shape[2] != 3 or not len(rotations) or not np.isfinite(rotations).all()):\n        raise ValueError('models_world must contain finite NxVx3 sampled meshes')\n    bad = b['result']['segments'][-1]")
    renderer=replace_once(renderer,'    centre = (np.min(np.vstack([local, obstacle]), axis=0)', '    if rotations is not None:\n        local = rotations.reshape(-1, 3)\n    centre = (np.min(np.vstack([local, obstacle]), axis=0)')
    renderer=replace_once(renderer,'    frames = []\n    for index', '    if rotations is not None:\n        trajectory = [start] * len(rotations)\n    frames = []\n    for index')
    renderer=replace_once(renderer,'        current_model = current + model', '        current_model = current + model if rotations is None else rotations[index]')
    proposed={'motion.py':motion,'refusal_video.py':renderer,'tool_roll.py':(root/'tool_roll.py').read_text()}
    patch=[]
    for name,text in proposed.items():
        (out/name).write_text(text)
        patch.extend(difflib.unified_diff(sources.get(name,'').splitlines(keepends=True),text.splitlines(keepends=True),fromfile='a/hub/'+name if name in sources else '/dev/null',tofile='b/hub/'+name))
    (root/'code.patch').write_text(''.join(patch));print(root/'code.patch')


if __name__=='__main__':main()
