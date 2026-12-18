"""Summarize saved endpoint CAD audits without live state or camera access.

Last checked 2026-10-12. Separates the preferred 2-degree closing-axis level
and 2-mm finger clearance from actual modeled table interpenetration. These
are numerical counterfactuals, not motion authorization or measured visibility.
Usage: python summarize_endpoint_tradeoffs.py REPORT ... --output FILE
"""
import argparse
import json
from pathlib import Path


def summarize(report):
    rows = report['candidates']

    def details(row):
        fractions = [case['occluded_fraction'] for frame in row['frames']
                     for case in frame['height_cases']]
        return {
            'index': row['index'], 'tool_axis': row['tool_axis'],
            'jaw_offset_mm': row['jaw_offset_m'] * 1000,
            'level_deg': row['level_deg'],
            'minimum_finger_height_mm': row['minimum_finger_height_m'] * 1000,
            'minimum_housing_height_mm': row['minimum_housing_height_m'] * 1000,
            'minimum_full_tool_height_mm': row['minimum_full_tool_height_m'] * 1000,
            'predicted_cap_uncovered_fraction_range': [1-max(fractions), 1-min(fractions)],
            'frames': row['frames'],
            'original_filter_reasons': row['physical_rejection_reasons'],
        }

    def ranked(ignored, minimum_finger):
        selected = [r for r in rows
                    if not (set(r['physical_rejection_reasons']) - set(ignored))
                    and r['minimum_finger_height_m'] >= minimum_finger
                    and r['minimum_housing_height_m'] >= 0]
        selected.sort(key=lambda r: (r['worst_cap_occluded_fraction'], r['level_deg']))
        return [details(r) for r in selected]

    return {
        'source_probe': report['probe'],
        'unique_numerically_valid_grasp_count': len(rows),
        'original_filters': ranked([], 0),
        'ignore_level_only_keep_2mm_finger_clearance': ranked(['closing_axis_tilt'], .002),
        'ignore_level_keep_no_tool_interpenetration': ranked(['closing_axis_tilt', 'open_finger_height'], 0),
        'limits': [
            'Level and clearance thresholds are preferences; this comparison does not change any live guard.',
            'Uncovered pixels are CAD predictions on archived side masks, not observed current or future visibility.',
            'Cap height and axial pad span remain explicit geometric hypotheses; all trajectories need fresh checks.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', nargs='+', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = {str(path): summarize(json.loads(path.read_text())) for path in args.reports}
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    for path, report in result.items():
        print(path)
        for name in ('original_filters', 'ignore_level_only_keep_2mm_finger_clearance',
                     'ignore_level_keep_no_tool_interpenetration'):
            print(name, [{'index': r['index'], 'level_deg': r['level_deg'],
                         'finger_mm': r['minimum_finger_height_mm'],
                         'uncovered': r['predicted_cap_uncovered_fraction_range']} for r in report[name]])


if __name__ == '__main__':
    main()
