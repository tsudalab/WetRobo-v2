"""Evaluate per-finger visual closure hypotheses; first evidence 2026-10-17."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import time


def evaluate_contact_review(review, *, now_s, max_age_s=120):
    """Return a closure candidate or named correction, never command a robot.

    review: image_path, image_sha256, frame_s, fingers:{left/right:{placement,
    evidence}}, target_in_gap:bool, opposing_sides:bool, target_moved:bool,
    bounded_trial_justified:bool, depth_limitations:str. A truthful description
    of uncertainty is required; the caller owns the visual interpretation.
    """
    if not math.isfinite(now_s) or not math.isfinite(max_age_s) or max_age_s <= 0:
        raise ValueError('Finite time and positive maximum age required')
    frame_s = review.get('frame_s')
    if not isinstance(frame_s, (int, float)) or not math.isfinite(frame_s):
        return dict(status='review_required', reasons=['missing_frame_time'])
    if not 0 <= now_s - frame_s <= max_age_s:
        return dict(status='review_required', reasons=['stale_image'])
    image_path = Path(review.get('image_path', ''))
    if not image_path.is_file() or hashlib.sha256(image_path.read_bytes()).hexdigest() != review.get('image_sha256'):
        return dict(status='review_required', reasons=['image_binding_failed'])
    fingers = review.get('fingers', {})
    placements = []
    for name in ('left', 'right'):
        finger = fingers.get(name, {})
        if not isinstance(finger.get('evidence'), str) or not finger['evidence'].strip():
            return dict(status='review_required', reasons=[name + '_evidence_missing'])
        placements.append(finger.get('placement', 'unknown'))
    if 'on_top_or_rim' in placements:
        return dict(status='lift_and_realign', reasons=['top_or_rim_contact'], closure_candidate=False)
    if review.get('target_moved') is True:
        return dict(status='relocalize', reasons=['target_displaced'], closure_candidate=False)
    reasons = []
    if placements != ['beside_target', 'beside_target']:
        reasons.append('both_side_overlaps_not_reviewed')
    for key in ('target_in_gap', 'opposing_sides', 'bounded_trial_justified'):
        if review.get(key) is not True:
            reasons.append(key + '_not_established')
    if review.get('target_moved') is not False:
        reasons.append('target_motion_unknown')
    if not isinstance(review.get('depth_limitations'), str) or not review['depth_limitations'].strip():
        reasons.append('depth_uncertainty_not_recorded')
    return dict(status='review_required' if reasons else 'closure_candidate',
                closure_candidate=not reasons, reasons=reasons, grasp_confirmed=False,
                image_path=str(image_path), frame_s=frame_s,
                next_requirement='Public pose/path/load guards, then actual close and lift imagery')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--review', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--now-s', type=float, help='Offline replay only; default uses current time')
    a = p.parse_args()
    result = evaluate_contact_review(json.loads(a.review.read_text()), now_s=time.time() if a.now_s is None else a.now_s)
    result['offline_replay'] = a.now_s is not None
    a.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
