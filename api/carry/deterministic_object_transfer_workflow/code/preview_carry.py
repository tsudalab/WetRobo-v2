"""Refresh reviewed stationary shape and preview native carry, 2026-10-13.

Read-only preflight; never passes execute. Input geometry remains explicit.
"""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
from refresh_shape import refresh

def command(config, inputs, refreshed, output, python=sys.executable):
    """Build a read-only command with explicit, validated orientation intent."""
    cmd=[python,str(Path(__file__).with_name('translate.py')),'--hub-root',config['hub_root'],
         '--observation',inputs['observation'],'--lift-report',inputs['lift_report'],
         '--reviewed-views',refreshed['native_views'],'--current-silhouette',refreshed['shape'],
         '--object-size-prior',inputs['object_size_prior'],'--raw-box',*map(str,inputs['raw_box']),
         '--object-height-bound-m',str(inputs['object_height_bound_m']),
         '--direction',*map(str,inputs['direction']),'--distance-m',str(inputs['distance_m']),
         '--output',str(Path(output)/'primitive')]
    if inputs.get('reviewed_scene'):
        cmd += ['--reviewed-scene',inputs['reviewed_scene']]
    if 'tool_axis' in inputs:
        axis = inputs['tool_axis']
        if (inputs.get('preserve_tool_axis') or not isinstance(axis, (list, tuple)) or len(axis) != 3 or
                not all(isinstance(value, (int, float)) and math.isfinite(value) for value in axis) or
                math.sqrt(sum(value*value for value in axis)) <= 1e-12):
            raise ValueError('Explicit tool_axis must be finite/nonzero and exclusive with preserve_tool_axis')
        cmd += ['--tool-axis',*map(str,axis)]
    elif inputs.get('preserve_tool_axis'):
        cmd += ['--preserve-tool-axis']
    return cmd


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True,type=Path)
    p.add_argument('--inputs',required=True,type=Path)
    p.add_argument('--profile',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    config=json.loads(args.config.read_text()); inputs=json.loads(args.inputs.read_text())
    args.output.mkdir(exist_ok=False,parents=True)
    refreshed=refresh(config['hub_root'],args.profile,inputs['current_silhouette'],args.output/'shape.json')
    cmd=command(config, inputs, refreshed, args.output)
    (args.output/'command.json').write_text(json.dumps(cmd,indent=2)+'\n')
    raise SystemExit(subprocess.run(cmd).returncode)


if __name__=='__main__':
    main()
