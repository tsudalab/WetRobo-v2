"""Offline full camera pose fit from paired finger motion, 2026-10-16.

Fits camera translation and rotation using both open-only and closed-only image
regions. Mount angle stays measured. Never writes calibration. Adapted from the
lab's fit_mount_images.py; recorded joints reconstruct the pose without motion.
Requires independent pose validation before any fitted values can be accepted.
"""
import argparse
import json
from pathlib import Path
import sys
import cv2
import numpy as np
from scipy.optimize import differential_evolution, minimize
from scipy.spatial.transform import Rotation
from PIL import Image, ImageDraw

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('record', type=Path)
    parser.add_argument('--candidate', type=Path, help='Validate a saved candidate at this independent pose without fitting')
    parser.add_argument('--initial',type=Path,required=True)
    parser.add_argument('--hub-root',type=Path,required=True)
    args = parser.parse_args()
    sys.path.insert(0,str(args.hub_root))
    from hub import clearance,registry
    from hub.motion import Arm
    record = json.loads(args.record.read_text())
    data = np.load(record['data'])
    arm = Arm(record['before']['arm'], token='')
    arm.ik.update_configuration(np.array(record['after']['q_rad']))
    camera=record['measurement']['camera']
    original = json.loads((registry.ROOT/'registry/calibration'/f'{camera}.json').read_text())
    transform = np.asarray(json.loads(args.initial.read_text())['candidate_transform'])
    pose=arm.ik.forward_kinematics()
    origin=pose.translation()
    r6=pose.rotation().as_matrix()@Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
    r6=r6@Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
    r0 = r6 @ Rotation.from_euler('z', -arm.profile['tool']['mount_rotation_deg'], degrees=True).as_matrix()
    gray = [np.mean(np.stack([data[f'rgb_{i}'] for i in range(a, a+4)]), axis=(0, 3)) for a in (0, 4, 8)]
    h, w = gray[0].shape
    threshold = np.maximum(25, 3*np.abs(gray[0]-gray[2]))
    observed = [((gray[1]-gray[0]) > threshold) & (gray[0] < 100),
                ((gray[0]-gray[1]) > threshold) & (gray[1] < 100)]
    # The repeated-open image rejects lighting/noise; limit to the model vicinity.
    centre_cam = (origin + r0 @ clearance.JAW_POINT_LINK6 - transform[:3, 3]) @ transform[:3, :3]
    fx, fy, cx, cy = data['intrinsics']
    uv = np.array([centre_cam[0]/centre_cam[2]*fx+cx, centre_cam[1]/centre_cam[2]*fy+cy])
    yy, xx = np.mgrid[:h, :w]
    finger_cam = (origin + clearance.tool_parts(.9914)[1] @ r6.T - transform[:3, 3]) @ transform[:3, :3]
    finger_uv = np.c_[finger_cam[:, 0]/finger_cam[:, 2]*fx+cx, finger_cam[:, 1]/finger_cam[:, 2]*fy+cy]
    radius_px = np.max(np.linalg.norm(finger_uv-uv, axis=1)) + .035*max(fx, fy)/centre_cam[2]
    near = (xx-uv[0])**2+(yy-uv[1])**2 < radius_px**2
    # Silhouette change requires background in one image and finger in the other.
    # Brightness changes between two dark finger surfaces are not missing geometry.
    level, _ = cv2.threshold(np.r_[gray[0][near], gray[1][near]].astype('uint8'), 0, 255, cv2.THRESH_BINARY+cv2.THRESH_OTSU)
    observed[0] &= (gray[0] < level-10) & (gray[1] > level+10)
    observed[1] &= (gray[1] < level-10) & (gray[0] > level+10)
    observed = [m & near for m in observed]
    # Stable moving fingers define their own ROI. Closure-only changes on the
    # cable or wrist are not finger measurements; preserve their excluded count.
    count, labels, stats, _ = cv2.connectedComponentsWithStats(observed[0].astype('uint8'))
    kept = np.zeros_like(observed[0])
    largest = int(stats[1:, cv2.CC_STAT_AREA].max()) if count > 1 else 0
    for label in range(1, count):
        if stats[label, cv2.CC_STAT_AREA] >= max(30, .1*largest):
            kept |= labels == label
    ys, xs = np.nonzero(kept)
    if len(xs) < 50:
        raise RuntimeError('No stable finger-motion components')
    hull = cv2.convexHull(np.c_[xs, ys].astype('int32'))
    finger_roi = np.zeros((h, w), dtype='uint8')
    cv2.fillConvexPoly(finger_roi, hull, 1)
    radius = max(2, round(.1*max(np.ptp(xs), np.ptp(ys))))
    finger_roi = cv2.dilate(finger_roi, np.ones((2*radius+1, 2*radius+1), 'uint8')) > 0
    excluded = [int((m & ~finger_roi).sum()) for m in observed]
    observed = [m & finger_roi for m in observed]
    if min(m.sum() for m in observed) < 50:
        raise RuntimeError('Insufficient independent moving-finger image regions')
    x0, x1 = max(0, int(uv[0]-150)), min(w, int(uv[0]+150))
    y0, y1 = max(0, int(uv[1]-150)), min(h, int(uv[1]+150))
    observed = [m[y0:y1, x0:x1] for m in observed]
    shape = observed[0].shape
    models = [np.vstack(clearance.tool_parts(ratio)).reshape(-1, 3, 3) for ratio in (.9914, .0014)]

    def render(params):
        shift = np.asarray(params[:3])
        rotation = r6
        camera_rotation=Rotation.from_rotvec(params[3:]).as_matrix()@transform[:3,:3]
        masks = []
        for tri in models:
            cam = (origin + tri @ rotation.T - transform[:3, 3] - shift) @ camera_rotation
            uv = np.stack([cam[..., 0]/cam[..., 2]*fx+cx-x0, cam[..., 1]/cam[..., 2]*fy+cy-y0], axis=-1)
            mask = np.zeros(shape, dtype='uint8')
            for polygon in np.rint(uv).astype('int32'):
                cv2.fillConvexPoly(mask, polygon, 1)
            masks.append(mask > 0)
        return [masks[0] & ~masks[1], masks[1] & ~masks[0]]

    def objective(params):
        predicted = render(params)
        return float(np.mean([1-(a & b).sum()/max(1, (a | b).sum()) for a, b in zip(observed, predicted)]))

    if args.candidate:
        from scipy.optimize import OptimizeResult
        saved = json.loads(args.candidate.read_text())
        saved_t=np.asarray(saved['candidate_transform'])
        params = np.r_[saved_t[:3, 3]-transform[:3, 3],Rotation.from_matrix(saved_t[:3,:3]@transform[:3,:3].T).as_rotvec()]
        best = OptimizeResult(x=params, fun=objective(params))
    else:
        fit = differential_evolution(objective, [(-.06, .06)]*3+[(-.12,.12)]*3, seed=23, popsize=7, maxiter=100, tol=.001, polish=False,x0=np.zeros(6))
        refined = minimize(objective, fit.x, method='Nelder-Mead', options={'maxiter':250, 'xatol':.00005, 'fatol':.00005})
        best = refined if refined.fun < fit.fun else fit
    prediction = render(best.x)
    distance_metrics = []
    for obs, pred in zip(observed, prediction):
        obs_distance = cv2.distanceTransform((~obs).astype('uint8'), cv2.DIST_L2, 5)
        pred_distance = cv2.distanceTransform((~pred).astype('uint8'), cv2.DIST_L2, 5)
        distances = np.r_[obs_distance[pred], pred_distance[obs]]
        distance_metrics.append({'p95_pixel':float(np.percentile(distances, 95)), 'mean_pixel':float(distances.mean())})
    overlay = data['rgb_0'].copy()
    roi = overlay[y0:y1, x0:x1]
    for obs, pred, channel in zip(observed, prediction, (1, 2)):
        roi[obs, 0] = 255
        roi[pred, channel] = 255
    prefix = args.record.with_name(args.record.stem+('-motion-validate-'+args.candidate.parent.name if args.candidate else '-motion-fit'))
    if prefix.with_suffix('.json').exists():
        raise FileExistsError(f'Refusing to overwrite evidence: {prefix}')
    panel = Image.new('RGB', (2*shape[1], 2*shape[0]))
    for i, (label, mask) in enumerate(zip(('open observed', 'open predicted', 'closed observed', 'closed predicted'), (observed[0], prediction[0], observed[1], prediction[1]))):
        tile = Image.fromarray((mask*255).astype('uint8')).convert('RGB')
        ImageDraw.Draw(tile).text((5, 5), label, fill='red')
        panel.paste(tile, ((i%2)*shape[1], (i//2)*shape[0]))
    panel.save(prefix.with_name(prefix.name+'-regions.jpg'))
    Image.fromarray(overlay).save(prefix.with_suffix('.jpg'))
    Image.fromarray(overlay).save(registry.ROOT/'state/analysis/labowner'/prefix.with_suffix('.jpg').name)
    candidate = transform.copy()
    candidate[:3, 3] += best.x[:3]
    candidate[:3,:3]=Rotation.from_rotvec(best.x[3:]).as_matrix()@transform[:3,:3]
    report = {'translation_correction_m': best.x[:3].tolist(), 'mount_rotation_deg': arm.profile['tool']['mount_rotation_deg'],
              'mean_iou': 1-float(best.fun), 'original_mean_iou':1-objective(np.zeros(6)),
              'candidate_transform':candidate.tolist(), 'original_calibration':original,
              'r0':r0.tolist(), 'origin':origin.tolist(), 'recorded':False,
              'image':str(prefix.with_suffix('.jpg'))}
    report['validation_only'] = bool(args.candidate)
    report['symmetric_region_distance'] = distance_metrics
    report['excluded_nonfinger_changed_pixels'] = excluded
    report['foreground_background_threshold'] = float(level)
    prefix.with_suffix('.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k not in ['original_calibration', 'r0']}, indent=2))


if __name__ == '__main__':
    main()
