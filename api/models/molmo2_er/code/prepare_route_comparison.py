"""Convert a saved raw/SAM pair and render the separately selected raw adapter.

Last checked 2026-10-12. Uses unchanged lift_route/anchored_adapter mathematics,
preserves every generated point, adds the explicitly requested H constraint,
and publishes only annotated analysis artifacts. No robot or GPU operations.
"""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from lift_route import convert
from anchored_adapter import anchored


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-run', type=Path, required=True)
    parser.add_argument('--pair-dir', type=Path, required=True)
    parser.add_argument('--publish-member')
    parser.add_argument('--context-note', required=True)
    args = parser.parse_args()
    source, pair = args.source_run.resolve(), args.pair_dir.resolve()
    original_manifest = pair / 'manifest.json'
    manifest = json.loads(original_manifest.read_text())
    obs = json.loads((source / 'observation.json').read_text())
    with np.load(source / 'frame_1.npz', allow_pickle=False) as archive:
        intrinsics = archive['intrinsics']
    summaries = []
    for condition in ('raw', 'sam'):
        case_id = source.name + '_' + condition + '_exact_AB'
        case = next(c for c in manifest['cases'] if c['id'] == case_id)
        single = copy.deepcopy(manifest)
        single['cases'] = [case]
        manifest_path = pair / (condition + '_manifest.json')
        manifest_path.write_text(json.dumps(single, indent=2) + '\n')
        result_path = pair / 'results' / case_id / 'route_json/result.json'
        original = convert(source, result_path, manifest_path=manifest_path)
        candidate_path = pair / (condition + '_unmodified_candidate.json')
        candidate_path.write_text(json.dumps(original, indent=2, allow_nan=False) + '\n')
        choices = [('unmodified', original, candidate_path)]
        if condition == 'raw':
            adapted = anchored(original, obs, intrinsics, append_measured_hover_anchor=True)
            adapted_path = pair / 'raw_anchored_hover_candidate.json'
            adapted_path.write_text(json.dumps(adapted, indent=2, allow_nan=False) + '\n')
            choices.append(('anchored_hover', adapted, adapted_path))
        for name, candidate, saved_path in choices:
            output = pair / (condition + '_' + name + '_comparison.jpg')
            command = [sys.executable, str(Path(__file__).with_name('render_route.py')),
                       '--run-dir', str(source), '--manifest', str(manifest_path),
                       '--result', str(result_path), '--candidate', str(saved_path),
                       '--output', str(output), '--side-by-side', '--context-note', args.context_note]
            if args.publish_member:
                command.extend(['--publish-member', args.publish_member])
            subprocess.run(command, check=True)
            report = json.loads(output.with_suffix('.json').read_text())
            summaries.append({'condition': condition, 'mapping': name, 'candidate': str(saved_path),
                              'status': candidate['status'], 'blocking_reasons': candidate['blocking_reasons'],
                              'publication': report.get('publication')})
    record = {'source_run': str(source), 'context_note': args.context_note,
              'robot_actions': False, 'comparisons': summaries}
    (pair / 'route_comparison_publications.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(record, indent=2))


if __name__ == '__main__':
    main()
