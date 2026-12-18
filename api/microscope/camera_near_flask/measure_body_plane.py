"""Inspect an observed flask-face depth plane and base-edge rays, 2026-10-18.

Only selected visible face pixels inside an explicit foreground depth interval
are fitted. Report residuals and sample count; no release or motion authority.
Rectangular-face identity and the depth interval require image review.

Reuse audit, 2026-10-24: find_api returned hub.calibrate, hub.vision and
inspect-grasp-alignment. calibrate estimates camera-to-arm extrinsics, not this
selected object's face. vision.table_plane selects a large table surface and
requires 500 valid samples; its private _fit_planes requires at least 300
samples before fitting. The reviewed cap disk in cap374 has only 211 samples.
The shared inspect-grasp-alignment/grasp_alignment API measures projected 2D
lines, not a depth plane. Therefore this pre-existing body-plane estimator was
made importable (fit_observed_plane), not copied into a second estimator.
inspect-grasp-alignment/face_plane imports it and reuses hub.vision backprojection
and depth sampling. This does not estimate or modify camera registration.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw

def fit_observed_plane(points, *, min_points=12, residual_floor_m=.003, mad_multiplier=3.):
    """Fit reviewed camera-frame surface samples; no robot transform or motion.

    Extracted from this script on 2026-10-24 after find_api found the existing
    SVD fit. Selection identity and depth mixing remain the caller's evidence.
    Parameters control estimation, not actuator permission. Returns fit and mask.
    """
    camera = np.asarray(points, dtype=float)
    if camera.ndim != 2 or camera.shape[1] != 3 or not np.isfinite(camera).all():
        raise ValueError('Expected finite Nx3 surface points')
    if min_points < 3 or residual_floor_m < 0 or mad_multiplier < 0:
        raise ValueError('Invalid plane estimation parameters')
    if len(camera) < min_points:
        raise ValueError(f'Fewer than {min_points} foreground face points')
    center = np.median(camera, axis=0)
    _, _, vh = np.linalg.svd(camera-center, full_matrices=False)
    residual = (camera-center) @ vh[-1]
    centered = residual-np.median(residual)
    keep = abs(centered) <= max(residual_floor_m, mad_multiplier*np.median(abs(centered)))
    if keep.sum() < min_points:
        raise ValueError('Too few surface samples remain for a plane estimate')
    center = np.mean(camera[keep], axis=0)
    _, sv, vh = np.linalg.svd(camera[keep]-center, full_matrices=False)
    if sv[1] <= np.finfo(float).eps*max(1., sv[0])*len(camera):
        raise ValueError('Collinear surface samples do not define a plane')
    normal = vh[-1]
    if normal @ center > 0:
        normal = -normal  # stable sign toward the camera
    offset = -normal @ center
    result = dict(points=len(camera), inliers=int(keep.sum()),
                  center_camera_m=center.tolist(), face_normal_camera=normal.tolist(),
                  face_offset_camera_m=float(offset), singular_values_m=sv.tolist(),
                  rms_m=float(np.sqrt(np.mean((camera[keep]@normal+offset)**2))),
                  depth_range_m=[float(camera[:,2].min()), float(camera[:,2].max())])
    return result, keep


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ('hub-root', 'observation', 'selection', 'output'):
        p.add_argument('--'+k, type=Path, required=True)
    a = p.parse_args()
    sys.path.insert(0, str(a.hub_root))
    from hub import vision
    obs = json.loads((a.observation/'report.json').read_text())
    data = np.load(a.observation/'frame.npz')
    spec = json.loads(a.selection.read_text())
    rgb, dep = data['rgb'], data['depth']
    h, w = rgb.shape[:2]
    dh, dw = dep.shape
    fx, fy, cx, cy = data['intrinsics']
    f = vision.Frame(obs['camera'], rgb, dep, fx, fy, cx, cy, w/dw, h/dh, obs['frame_s'])
    rr, cc = np.indices(dep.shape)
    u, v = (cc+.5)*w/dw-.5, (rr+.5)*h/dh-.5
    x0, y0, x1, y1 = np.array(spec['box_raw_norm'])*[w-1,h-1,w-1,h-1]
    lo, hi = spec['camera_depth_hypothesis_m']
    mask = (u>=x0)&(u<=x1)&(v>=y0)&(v<=y1)&vision.valid_depth(dep)&(dep>=lo)&(dep<=hi)
    rows, cols = np.nonzero(mask)
    camera = vision.backproject(f, rows, cols)
    result, keep = fit_observed_plane(camera)
    normal, offset = np.array(result['face_normal_camera']), result['face_offset_camera_m']
    pix = np.array(spec['face_corners_upright_px'])
    uv = np.c_[pix[:,1], h-1-pix[:,0]]
    rays = np.c_[(uv[:,0]-cx)/fx, (uv[:,1]-cy)/fy, np.ones(len(uv))]
    corners = rays*(-offset/(rays@normal))[:,None]
    robot = vision.to_robot(obs['camera'], corners)
    long = robot[0]+robot[1]-robot[2]-robot[3]
    long /= np.linalg.norm(long)
    up = np.array(obs['vertical'])
    up /= np.linalg.norm(up)
    result.update(observation=str(a.observation), selection=spec,
        corners_robot_m=robot.tolist(),
        edge_lengths_m=np.linalg.norm(np.roll(robot,-1,axis=0)-robot,axis=1).tolist(),
        body_axis_robot=long.tolist(),
        body_axis_elevation_deg=float(np.degrees(np.arcsin(np.clip(long@up,-1,1)))),
        base_front_mid_robot_m=((robot[2]+robot[3])/2).tolist(),
        limitation='Selected opaque markings on transparent face; identity, mixed-depth bias and stability require review')
    a.output.mkdir(parents=True, exist_ok=False)
    (a.output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    np.savez_compressed(a.output/'points.npz', camera=camera, inliers=keep)
    im = Image.fromarray(rgb)
    dr = ImageDraw.Draw(im)
    dr.rectangle([x0,y0,x1,y1], outline='yellow', width=2)
    dr.polygon([tuple(p) for p in uv], outline='cyan', width=2)
    im.rotate(-obs['rotation_cw_deg'], expand=True).save(a.output/'selection.png')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
