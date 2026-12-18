"""One-call, read-only multicamera evidence; first live validation 2026-10-22.

Broker reads are parallel, not hardware synchronized. Raw evidence is retained;
the overview is for comparison, not a substitute for resolving contact detail.
"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image, ImageDraw


def snapshot_all(*, arm=None, cameras=None, output=None, regions=None, member=None):
    """Capture configured live views and publish one sheet plus original images.

    Explicit cameras are required: missing/stale frames fail the call. With no
    selection, discover live brokers and record unavailable cameras. No motion.
    Regions are optional normalized RAW-image boxes keyed by camera name.
    """
    from hub import identity, registry, vision
    from hub.motion import Arm
    started = time.perf_counter()
    member = member or identity.current_member() or 'operator'
    if Path(member).name != member or member in ('.', '..'):
        raise ValueError('Invalid member name')
    configured = {v['name']: v for v in registry.devices()['cameras'].values()}
    unavailable = []
    if cameras is None:
        cameras = []
        for name in configured:
            try:
                meta = json.loads((vision.FRAMES/f'{name}.json').read_text())
                if meta.get('error') or not 0 <= time.time()-meta['unix_s'] < 2:
                    raise ValueError('not publishing fresh frames')
            except (OSError, ValueError, KeyError) as exc:
                unavailable.append({'camera': name, 'reason': str(exc)})
            else:
                cameras.append(name)
    cameras = list(cameras)
    if not cameras or len(set(cameras)) != len(cameras) or set(cameras)-configured.keys():
        raise ValueError('Select distinct configured cameras; at least one must be live')
    regions = regions or {}
    if set(regions)-set(cameras):
        raise ValueError('Detail regions must belong to selected cameras')
    for box in regions.values():
        if len(box) != 4 or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1):
            raise ValueError('Regions must be normalized raw-image boxes')
    published = registry.ROOT/'state/analysis'/member
    published.mkdir(parents=True, exist_ok=True)
    prefix = f'snapshot-{time.time_ns()}'
    output = Path(output).resolve() if output else published/prefix
    output.mkdir(parents=True, exist_ok=False)
    robot = Arm(arm, token='') if arm else None
    before = robot.state() if robot else None

    def read(name):
        frame = vision.snapshot(name)
        if not 0 <= frame.age_s < 2:
            raise RuntimeError(f'Stale {name} frame')
        return frame

    with ThreadPoolExecutor(max_workers=min(8, len(cameras))) as pool:
        frames = list(pool.map(read, cameras))
    after = robot.state() if robot else None
    change = float(np.max(np.abs(np.asarray(after['q_rad'])-before['q_rad']))) if robot else None
    stationary = change <= .0015 if change is not None else None
    tool_axis = robot.tool_axis().tolist() if robot else None
    vertical = robot.profile['frame']['vertical_m'] if robot else None
    result = dict(kind='stationary_multicamera_RGB_review', before=before, after=after,
                  frames=[], hardware_motion=False, unavailable_cameras=unavailable,
                  max_joint_change_rad=change, stationary=stationary,
                  timestamp_span_s=max(f.unix_s for f in frames)-min(f.unix_s for f in frames),
                  note='Parallel broker reads, not hardware synchronized; endpoint pose check only.')
    panels = []
    for frame in frames:
        name = frame.camera
        rotation = int(configured[name].get('rotate_cw_deg') or 0)
        raw = Image.fromarray(frame.rgb)
        raw_path = output/f'{name}-raw.png'
        raw.save(raw_path)
        observation = output/name
        observation.mkdir()
        raw.save(observation/'raw.png')
        np.savez_compressed(observation/'frame.npz', rgb=frame.rgb, depth=frame.depth,
                            intrinsics=[frame.fx, frame.fy, frame.cx, frame.cy])
        (observation/'report.json').write_text(json.dumps(dict(
            camera=name, frame_s=frame.unix_s, rotation_cw_deg=rotation,
            before=before, after=after, tool_axis=tool_axis, vertical=vertical,
            motion_commanded=False, stationary=stationary,
            timestamp_basis='broker publication, not hardware synchronization'), indent=2)+'\n')
        oriented = raw.rotate(-rotation, expand=True)
        image_name = f'{prefix}-{name}.png'
        oriented.save(output/image_name)
        oriented.save(published/image_name)
        overview = oriented.copy()
        overview.thumbnail((640, 850))
        detail = None
        if name in regions:
            x0, y0, x1, y1 = regions[name]
            detail = raw.crop((round(x0*raw.width), round(y0*raw.height),
                               round(x1*raw.width), round(y1*raw.height))).rotate(-rotation, expand=True)
        panels.append((name, frame.unix_s, overview, detail))
        result['frames'].append(dict(camera=name, frame_unix_s=frame.unix_s,
            raw=str(raw_path), display_rotated_cw_deg=rotation, image=str(output/image_name),
            observation=str(observation),
            url=f'{registry.MONITOR_URL}/analysis/{member}/{image_name}'))
    compose_start = time.perf_counter()
    width = max(660, max(p[3].width+20 if p[3] else 0 for p in panels))
    overview_height = max(p[2].height for p in panels)+70
    detail_height = max(p[3].height+45 if p[3] else 0 for p in panels)
    sheet = Image.new('RGB', (width*len(panels), overview_height+detail_height), 'white')
    draw = ImageDraw.Draw(sheet)
    for i, (name, stamp, overview, detail) in enumerate(panels):
        left = width*i+10
        draw.text((left, 8), f'{name} | overview (reduced)', fill='black')
        draw.text((left, 26), f'frame {stamp:.3f} | stationary={stationary}', fill='black')
        sheet.paste(overview, (left, 55))
        if detail:
            draw.text((left, overview_height+5), 'Reviewed region | original pixels', fill='black')
            sheet.paste(detail, (left, overview_height+30))
    sheet.save(output/'snapshot.png')
    sheet.save(published/f'{prefix}.png')
    result['snapshot'] = dict(image=str(output/'snapshot.png'),
        url=f'{registry.MONITOR_URL}/analysis/{member}/{prefix}.png',
        source=str(output/'report.json'), originals=[f['raw'] for f in result['frames']],
        overview_reduced=True, regions=regions, compose_s=time.perf_counter()-compose_start)
    result['elapsed_s'] = time.perf_counter()-started
    (output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    return result
