"""CLI for the composed API with exact-image selections supplied by its caller.

Added 2026-10-24. Emits a review request for each fresh capture; the agent supplies
the selection JSON after inspecting the images. Default is a motion-free preview.
No camera pixels, robot poses or human approval requirements are baked in.

Reuse audit2026-10-28: find_api returned align-grasp-direction and clearance.
The existing HubAlignmentAdapter already ranks runtime closing-axis levelness;
expose that option here for the user's equal-finger-height correction, retaining
the same exact-image measurement, public roll preview/execution and recapture.
"""
import argparse
import json
from pathlib import Path
import time

from face_alignment import HubAlignmentAdapter, HubPointingAlignmentAdapter, align_face_to_fingers, rotate_to_reveal, save


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--camera', required=True)
    p.add_argument('--cameras', nargs='+')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--duration-s', type=float, default=5.)
    p.add_argument('--sample-step-deg', type=float, default=1.)
    p.add_argument('--direction', type=int, choices=(-1, 1))
    p.add_argument('--level-closing-axis', action='store_true',
                   help='Rank by existing runtime support-level metric before projected image error')
    p.add_argument('--tolerance-deg', type=float)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--pointing-tilts-deg', type=float, nargs='+')
    p.add_argument('--response-trial', type=Path)
    p.add_argument('--detail-box', type=int, nargs=4, help='Raw-image review crop, supplied for the current scene')
    p.add_argument('--detail-scale', type=int, default=4)
    p.add_argument('--roll-for-visibility-deg', type=float,
                   help='Explicit signed visibility probe; caller monitors cameras and stops when tips become visible')
    args = p.parse_args()
    pointing = bool(args.pointing_tilts_deg or args.response_trial)
    adapter_class = HubPointingAlignmentAdapter if pointing else HubAlignmentAdapter
    options = dict(pointing_tilts_deg=args.pointing_tilts_deg, response_trial=args.response_trial) if pointing else {}
    adapter = adapter_class(args.hub_root, args.arm, args.camera, cameras=args.cameras,
                                   duration_s=args.duration_s, sample_step_deg=args.sample_step_deg,
                                   direction=args.direction, prefer_level=args.level_closing_axis, **options)
    if args.roll_for_visibility_deg is not None:
        if not args.execute:
            print(json.dumps(adapter.preview(args.roll_for_visibility_deg)))
            return
        report = rotate_to_reveal(adapter, args.output, args.roll_for_visibility_deg)
        print(json.dumps(dict(status=report['status'], error=report.get('error'),
                             report=str(args.output/'report.json'))), flush=True)
        return
    def select(views, image, phase):
        path = args.output/(phase+'_selection.json')
        request = dict(phase=phase, image=str(image), snapshot=views['snapshot'],
                       detail=views.get('alignment_detail'),
                       selection_file=str(path.resolve()), execute=args.execute,
                       instruction='Review all views; select requested face and actual matching tips on this exact raw image. For execution review the empty hand and rotation area. Save selection atomically.')
        save(args.output/(phase+'_request.json'), request)
        print(json.dumps(request), flush=True)
        while not path.is_file():
            time.sleep(.25)
        return json.loads(path.read_text())
    report = align_face_to_fingers(adapter, select, args.output, execute=args.execute,
                                   tolerance_deg=args.tolerance_deg,
                                   detail_box=args.detail_box, detail_scale=args.detail_scale)
    print(json.dumps(dict(status=report['status'], selected=report.get('selected'),
                         before_angle_deg=report.get('before', {}).get('projected_angle_difference_deg'),
                         after_angle_deg=report.get('after', {}).get('projected_angle_difference_deg'),
                         error=report.get('error'), motion_error=report.get('motion_error'),
                         report=str((args.output/'report.json').resolve()))), flush=True)
    if report['status'] in ('incomplete', 'motion_incomplete', 'no_roll_candidate', 'target_identity_changed'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
