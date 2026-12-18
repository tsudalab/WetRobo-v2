"""Render saved workspace-only flange samples without robot I/O, 2026-10-24.

Unlike a collision sweep, this has no obstacle cloud or physical movement.
Uses the recorded rounded samples and current profile bounds, clearly labelled.
"""
import argparse
import io
import json
from pathlib import Path
import shutil
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image


def render_workspace(*, report, profile, output, publish=None):
    source = json.loads(Path(report).read_text())
    audit = source['audit']
    if audit.get('kind') != 'workspace_only' or audit.get('ok') is not False:
        raise ValueError('A refused workspace-only audit is required')
    points = np.asarray([s['to_m'] for s in audit['segments']], float)
    refused = np.array([not s['inside_workspace'] for s in audit['segments']])
    limits = json.loads(Path(profile).read_text())['limits']
    low, high = np.array(limits['workspace_min_m']), np.array(limits['workspace_max_m'])
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    figure, axes = plt.subplots(3, 1, figsize=(8, 6), sharex=True)
    for i, axis in enumerate(axes):
        axis.plot(points[:, i], color='steelblue')
        axis.scatter(np.flatnonzero(refused), points[refused, i], color='red', s=7)
        axis.axhline(low[i], color='black', linestyle='--')
        axis.axhline(high[i], color='black', linestyle='--')
        span = max(float(np.ptp(points[:, i])), .02)
        axis.set_ylim(max(low[i]-.005, points[:, i].min()-span*.15),
                      min(high[i]+span*.8, points[:, i].max()+span*.15))
        axis.set_ylabel('xyz'[i]+' (m)')
        axis.grid(alpha=.2)
    axes[-1].set_xlabel('Saved nominal sample index (not elapsed time)')
    figure.suptitle('REJECTED BEFORE MOTION — predicted flange path\n'
                     'Red: recorded workspace violation; dashed: runtime bounds')
    figure.tight_layout()
    cursors = [axis.axvline(0, color='orange') for axis in axes]
    frames = []
    for index in np.linspace(0, len(points)-1, 30).astype(int):
        for cursor in cursors:
            cursor.set_xdata([index, index])
        buffer = io.BytesIO()
        figure.savefig(buffer, format='png')
        buffer.seek(0)
        frames.append(Image.open(buffer).convert('RGB'))
    frames[-1].save(output/'workspace-path.png')
    frames[0].save(output/'workspace-path.gif', save_all=True, append_images=frames[1:],
                   duration=100, loop=0)
    plt.close(figure)
    result = dict(source=str(report), profile=str(profile), motion_commanded=False,
        sample_count=len(points), violation_count=int(refused.sum()),
        maximum_recorded_bound_excess_m=float(np.maximum(low-points, points-high).max()),
        limitation='Saved rounded flange samples only; no collision cloud, payload model, '
            'physical motion or reconstructed joint trajectory.')
    if publish:
        publish = Path(publish)
        publish.mkdir(parents=True, exist_ok=True)
        for name in ('workspace-path.png', 'workspace-path.gif'):
            shutil.copy2(output/name, publish/(output.name+'-'+name))
    (output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('report', 'profile', 'output'):
        parser.add_argument('--'+name, required=True)
    parser.add_argument('--publish')
    print(json.dumps(render_workspace(**vars(parser.parse_args()))))
