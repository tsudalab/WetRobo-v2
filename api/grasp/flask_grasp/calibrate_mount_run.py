"""Record the hub's stationary open/close mounting measurement, 2026-10-10.

Uses hub.calibrate.mount_rotation with zero wrist turns and no automatic record.
Saves exact RGB-D frames for offline validation before changing a calibration.
Only public gripper commands run; the arm stays at its measured raised pose.
"""
import json
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import time
from unittest.mock import patch
import numpy as np
from PIL import Image

def render_finger_reviews(report, *, hub_root, output, review_boxes):
    """Reuse existing pixel comparison for measured aperture frames, without motion.

    Reuse audit2026-10-27: find_api identified actual-moving-finger-review,
    record_mount and review_fingers. Import the latter rather than duplicating
    image processing. Boxes are current upright normalized image selections.
    Missing frames/rendering errors preserve the actual aperture receipt.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'microscope/microscope_to_table'))
    from review_fingers import main as review_fingers
    results = {}
    for camera, box in review_boxes.items():
        folder = Path(output)/f'{camera}-finger-review'
        try:
            data = report['cameras'][camera]['data']
            review_fingers(['--record', str(Path(data).with_suffix('.json')),
                '--output', str(folder), '--hub-root', str(hub_root),
                '--camera', camera, '--box', *map(str, box)])
            results[camera] = dict(status='rendered', image=str(folder/'fingers.png'),
                                  source=data, box=box)
        except Exception as exc:
            results[camera] = dict(status='error', error=f'{type(exc).__name__}: {exc}')
    return results


def record_mount(*, hub_root, output, arm_name, camera, companion_cameras=(), review_boxes=None):
    """Record native opening measurement and synchronized companion publications.

    The native API owns commands and guards. No mount/camera value is adopted.
    Added companion capture 2026-10-24 for actual fingertip correspondence.
    """
    sys.path.insert(0, str(hub_root))
    from hub import calibrate, registry, vision, identity
    from hub.motion import Arm
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    arm = Arm(arm_name)
    before = arm.state()
    if before['gripper_ratio'] < .95:
        raise ValueError('Reviewed open empty hand required')
    prefix = output/'mount-measure'
    cameras = list(dict.fromkeys([camera, *companion_cameras]))
    frames = {name: [] for name in cameras}
    original = vision.snapshot

    def capture(*args, **kwargs):
        with ThreadPoolExecutor(max_workers=len(cameras)) as executor:
            futures = {name: executor.submit(original, name) for name in cameras}
            observed = {name: future.result() for name, future in futures.items()}
        for name, frame in observed.items():
            frames[name].append(frame)
        return observed[camera]

    report = {'before': before, 'motion_commanded': False, 'calibration_changed': False}
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    try:
        report['motion_commanded'] = True
        (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        with patch.object(vision, 'snapshot', side_effect=capture):
            report['measurement'] = calibrate.mount_rotation(arm_name, camera, wrist_turns_rad=(0.,), record=False)
    except Exception as exc:
        report['error'] = str(exc)
    finally:
        report['after'] = arm.state()
        report['cameras'] = {}
        for name, captured in frames.items():
            if captured:
                report['cameras'][name] = save_frames(captured, prefix.with_name(name), registry,
                                                     identity.current_member() or 'operator')
        report['max_joint_change_rad'] = float(np.max(np.abs(np.asarray(report['after']['q_rad'])-before['q_rad'])))
        if review_boxes:
            report['finger_reviews'] = render_finger_reviews(report, hub_root=hub_root,
                output=output, review_boxes=review_boxes)
        (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


def save_frames(frames, prefix, registry, member):
    """Persist original frames, phase indices and human-visible image links."""
    arrays = {}
    for i, frame in enumerate(frames):
        arrays[f'rgb_{i}'] = frame.rgb
        arrays[f'depth_{i}'] = frame.depth
    arrays['intrinsics'] = np.array([frames[0].fx, frames[0].fy, frames[0].cx, frames[0].cy])
    arrays['depth_scale'] = np.array([frames[0].scale_x, frames[0].scale_y])
    arrays['frame_times'] = np.array([f.unix_s for f in frames])
    np.savez_compressed(prefix.with_suffix('.npz'), **arrays)
    urls = []
    for label, index in [('open', 0), ('closed', 4), ('open_again', 8)]:
        if index >= len(frames):
            continue
        image = Image.fromarray(frames[index].rgb)
        name = f'mount-measure-{prefix.parent.name}-{prefix.name}-{label}.jpg'
        image.save(prefix.with_name(name))
        published = registry.ROOT / 'state/analysis' / member
        published.mkdir(parents=True, exist_ok=True)
        image.save(published / name)
        urls.append(f'{registry.MONITOR_URL}/analysis/{member}/{name}')
    report = {'images': urls, 'frames': len(frames), 'data': str(prefix.with_suffix('.npz')),
              'frame_times': [f.unix_s for f in frames]}
    prefix.with_suffix('.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--camera', default='side')
    parser.add_argument('--companion-camera', action='append', default=[])
    parser.add_argument('--review-boxes', type=Path,
                        help='JSON camera -> current upright normalized box; compose existing open/closed pixel review')
    args = parser.parse_args()
    result = record_mount(hub_root=args.hub_root, output=args.output, arm_name=args.arm,
                          camera=args.camera, companion_cameras=args.companion_camera,
                          review_boxes=json.loads(args.review_boxes.read_text()) if args.review_boxes else None)
    print(json.dumps(result, indent=2))
    if 'error' in result:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
