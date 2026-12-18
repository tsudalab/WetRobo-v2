"""Summarize the exact recorded refusal; no live robot/camera I/O, 2026-10-10."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('audit', type=Path)
    args = parser.parse_args()
    audit = json.loads(args.audit.read_text())
    evidence = audit['check'].get('refusal_evidence')
    if not evidence:
        raise RuntimeError('Audit has no rejected-path evidence')
    source = Path(evidence['arrays_path']).with_suffix('.json')
    record = json.loads(source.read_text())
    samples = record['samples']
    closest = min(samples, key=lambda sample: sample['clearance_m'])
    result = {'source': str(args.audit), 'evidence': str(source),
              'start_clearance_m': samples[0]['clearance_m'],
              'end_clearance_m': samples[-1]['clearance_m'],
              'minimum_at_fraction': closest['fraction'],
              'nearest_depth_height_above_table_m': audit['closest_point_height_above_table_m'],
              'lowest_model_height_above_table_m': audit['minimum_tool_height_above_table_m'],
              'motion_commanded': audit['motion_commanded'],
              'video_url': evidence.get('video_url', evidence.get('animation_url'))}
    args.audit.with_suffix('.summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
