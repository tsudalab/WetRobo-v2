"""Render rejected geometric paths without moving hardware; validated 2026-10-10.

The caller supplies the exact collision samples and point cloud. This module has
no motion imports. Retrospective reconstructions must explicitly identify their
missing evidence. Writes an MP4, GIF fallback, still, JSON and compressed arrays.
"""
from pathlib import Path
import json
import re
import subprocess
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
from hub import videotools  # noqa: E402
import time
import uuid

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def font(size):
    return ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', size)


def save(bundle, root, who, monitor_url, stem=None):
    who = re.sub(r'[^a-zA-Z0-9_-]', '_', who or 'operator')
    stem = stem or f'{time.strftime("%Y%m%d-%H%M%S")}-path-refused-{uuid.uuid4().hex[:8]}'
    folder = Path(root) / who
    folder.mkdir(parents=True, exist_ok=True)
    prefix = folder / stem
    arrays = {k: np.asarray(bundle[k]) for k in ('model', 'cloud', 'start', 'waypoints', 'rgb', 'transform', 'up', 'models_world') if k in bundle}
    metadata = {k: v for k, v in bundle.items() if k not in arrays}
    metadata['kind'] = 'geometric_path_check_not_physics_simulation'
    metadata['robot_motion_executed'] = False
    np.savez_compressed(str(prefix) + '.npz', **arrays)
    prefix.with_suffix('.json').write_text(json.dumps(metadata, indent=2) + '\n')
    frames = render(bundle)
    frames[0].save(prefix.with_suffix('.jpg'), quality=90)
    # GIF works on mobile even when the MP4 encoder is unavailable.
    gif_tmp = folder / (stem + '.tmp.gif')
    frames[0].save(gif_tmp, save_all=True, append_images=frames[1:], duration=100, loop=0)
    gif_tmp.replace(prefix.with_suffix('.gif'))
    video_error = None
    tmp = folder / (stem + '.tmp.mp4')
    try:
        encoded = subprocess.run([videotools.ffmpeg_exe(), '-v', 'error', '-y', '-f', 'rawvideo',
            '-pix_fmt', 'rgb24', '-s', '1000x720', '-r', '10', '-i', 'pipe:0',
            '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-movflags', '+faststart',
            str(tmp)], input=b''.join(np.asarray(f).tobytes() for f in frames),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
        if encoded.returncode:
            raise RuntimeError(encoded.stderr.decode()[-1000:])
        tmp.replace(prefix.with_suffix('.mp4'))
    except Exception as exc:
        video_error = str(exc)
        tmp.unlink(missing_ok=True)
    base = f'{monitor_url.rstrip("/")}/analysis/{who}/{stem}'
    result = {'animation_url': base + '.gif', 'video_url': None if video_error else base + '.mp4',
              'evidence_url': base + '.json', 'arrays_path': str(prefix.with_suffix('.npz')),
              'page_url': f'{monitor_url.rstrip("/")}/analysis/{who}'}
    if video_error:
        result['video_error'] = video_error
    return result


def render(b):
    model, cloud, start = (np.asarray(b[k], float) for k in ('model', 'cloud', 'start'))
    rotations = np.asarray(b['models_world'], float) if 'models_world' in b else None
    if rotations is not None and (rotations.ndim != 3 or rotations.shape[2] != 3 or not len(rotations) or not np.isfinite(rotations).all()):
        raise ValueError('models_world must contain finite NxVx3 sampled meshes')
    bad = b['result']['segments'][-1]
    points = np.vstack([start, np.asarray(b['waypoints'], float)[:bad['segment']+1]])
    obstacle = np.asarray(bad['closest_obstacle_m'], float)
    up = np.asarray(b.get('up', [0, 0, 1]), float)
    up /= np.linalg.norm(up)
    horizontal = obstacle - start
    horizontal -= up * (horizontal @ up)
    if np.linalg.norm(horizontal) < .001:
        horizontal = np.cross(up, [1., 0., 0.])
    if np.linalg.norm(horizontal) < .001:
        horizontal = np.cross(up, [0., 1., 0.])
    horizontal /= np.linalg.norm(horizontal)
    basis = np.stack([horizontal, up], axis=1)
    local = np.vstack([points[:, None, :] + model[None, ::max(1, len(model)//1500), :]]).reshape(-1, 3)
    if rotations is not None:
        local = rotations.reshape(-1, 3)
    centre = (np.min(np.vstack([local, obstacle]), axis=0) + np.max(np.vstack([local, obstacle]), axis=0))/2
    bounds = (np.vstack([local, obstacle]) - centre) @ basis
    scale = min(430 / max(np.ptp(bounds[:, 0])+.06, .15), 410 / max(np.ptp(bounds[:, 1])+.06, .15))
    def side(p):
        uv = (np.asarray(p)-centre) @ basis
        xy = np.c_[760+uv[:, 0]*scale, 370-uv[:, 1]*scale]
        xy[(xy[:, 0]<512)|(xy[:, 0]>985)|(xy[:, 1]<143)|(xy[:, 1]>590)] = np.nan
        return xy
    def dots(im, uv, colour, radius=0):
        uv = np.asarray(uv, float)
        uv = uv[np.isfinite(uv).all(axis=1)]
        if radius:
            d = ImageDraw.Draw(im)
            for x, y in uv:
                if 0 <= x < 1000 and 100 <= y < 600:
                    d.ellipse((x-radius, y-radius, x+radius, y+radius), fill=colour)
        else:
            a = np.asarray(im).copy()
            xy = np.rint(uv).astype(int)
            xy = xy[(xy[:, 0]>=0)&(xy[:, 0]<1000)&(xy[:, 1]>=100)&(xy[:, 1]<600)]
            a[xy[:, 1], xy[:, 0]] = colour
            im.paste(Image.fromarray(a))
    base = Image.new('RGB', (1000, 720), '#f6f7f9')
    d = ImageDraw.Draw(base)
    d.text((24, 12), '経路チェック拒否：予測表示（実機は動いていません）', font=font(25), fill='#172136')
    note = '保存記録から再構成／当時の全点群なし' if b.get('retrospective') else '判定に使った点群・手先モデルを保存したもの'
    d.text((24, 53), note, font=font(18), fill='#87440b' if b.get('retrospective') else '#465568')
    d.rectangle((510, 112, 987, 592), fill='white', outline='#d9dfe7')
    # The right pane is metric; points behind the tool stay visible for inspection.
    near = cloud[np.linalg.norm(cloud-centre, axis=1) < .55]
    dots(base, side(near[::max(1, len(near)//10000)]), (172, 185, 200))
    d = ImageDraw.Draw(base)
    d.text((528, 118), '幾何モデル側面図（縦：実際の上方向）', font=font(17), fill='#263449')
    d.text((24, 608), f'記録された最小距離 {bad["min_clearance_m"]*1000:.1f} mm ／ 必要な余裕 {b["result"]["margin_m"]*1000:.1f} mm', font=font(23), fill='#ac2638')
    d.text((24, 651), '水色：手先の仮想移動　赤点：障害物　赤輪：必要な余裕（開始姿勢も判定）', font=font(18), fill='#263449')
    d.text((24, 684), '物理シミュレーションではありません。接触・押し込み・実機の軌跡を再現する表示ではありません。', font=font(14), fill='#526070')
    photo = b.get('rgb')
    project = None
    if photo is not None:
        photo = Image.fromarray(np.asarray(photo, np.uint8))
        original = photo.size
        photo.thumbnail((474, 475))
        px, py = 18+(474-photo.width)//2, 112
        base.paste(photo, (px, py))
        T = np.asarray(b['transform'], float)
        fx, fy, cx, cy = b['intrinsics']
        def project(p):
            cam = (np.asarray(p)-T[:3, 3]) @ T[:3, :3]
            valid = cam[:, 2] > .01
            uv = np.full((len(cam), 2), np.nan)
            uv[valid] = np.c_[cam[valid, 0]/cam[valid, 2]*fx+cx, cam[valid, 1]/cam[valid, 2]*fy+cy]
            return uv * [photo.width/original[0], photo.height/original[1]] + [px, py]
    else:
        ImageDraw.Draw(base).text((35, 190), '当時のカメラ画像なし\n右図で記録された経路を確認できます', font=font(20), fill='#526070')
    trajectory = []
    for a, z in zip(points[:-1], points[1:]):
        trajectory.extend(a + t*(z-a) for t in np.linspace(0, 1, 40))
    if rotations is not None:
        trajectory = [start] * len(rotations)
    frames = []
    for index in np.linspace(0, len(trajectory)-1, 60).astype(int):
        frame = base.copy()
        current = trajectory[index]
        current_model = current + model if rotations is None else rotations[index]
        dots(frame, side(current_model), (0, 155, 189))
        dots(frame, side(obstacle[None]), (223, 37, 69), radius=6)
        d = ImageDraw.Draw(frame)
        ox, oy = side(obstacle[None])[0]
        radius = b['result']['margin_m'] * scale
        d.ellipse((ox-radius, oy-radius, ox+radius, oy+radius), outline='#d63659', width=2)
        closest = current_model[np.argmin(np.linalg.norm(current_model-obstacle, axis=1))]
        d.line([tuple(v) for v in side(np.asarray([closest, obstacle]))], fill='#d63659', width=2)
        line = side(points)
        d.line([tuple(v) for v in line], fill='#5b51cb', width=3)
        d.text((535, 555), f'仮想経路 {index/max(1,len(trajectory)-1)*100:.0f} %', font=font(19), fill='#263449')
        if project is not None:
            dots(frame, project(current_model), (0, 220, 240))
            dots(frame, project(obstacle[None]), (255, 35, 65), radius=5)
        frames.append(frame)
    return frames + [frames[-1]]*15
