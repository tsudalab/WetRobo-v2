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


TURN_WAIT_S = 20.0     # four camera modules on one USB 2.0 bus take turns: a frame each about every 6 s


def next_turn(name, since, timeout_s=TURN_WAIT_S):
    """Wait until a camera that takes turns (camd turn_group) publishes a frame whose turn began after `since`.

    Such a camera gives a frame every few seconds, so its newest one may predate the call. On a wrist (module on
    arm3, module2 on arm4, 2026-12-07) that frame shows where the hand was before the last move; snapshot_all
    used to drop these cameras as stale every time, and the wrist views never reached the agent."""
    from hub import vision
    # While an arm is in use its wrist camera streams on and the group's other cameras get a turn only when asked
    # (hub/camd.py turn_choice): ask. A sandboxed script cannot write the request; it gets the newest frame of a camera
    # whose arm is idle at once instead (nobody can move that arm, so its hand is where the frame shows it).
    try:
        want = vision.FRAMES/f'{name}.{time.time_ns()}.want.tmp'
        want.write_text(repr(since))
        want.replace(vision.FRAMES/f'{name}.want')
        asked = True
    except OSError:
        asked = False
    deadline = time.time()+timeout_s
    while time.time() < deadline:
        try:
            meta = json.loads((vision.FRAMES/f'{name}.json').read_text())
            if not meta.get('error') and meta['unix_s']-float(meta.get('turn_s') or 0) >= since:
                return meta
            if not asked and not meta.get('error') and _bus_streams_another(name, meta.get('turn_group')):
                return {**meta, 'stale_s': round(time.time()-meta['unix_s'], 1),
                        'stale_why': 'the bus streams the wrist camera of an arm in use; this arm is idle'}
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(0.1)
    raise RuntimeError(f'{name}: no frame taken after the call within {timeout_s:.0f} s')


def _bus_streams_another(name, group):
    """Whether another camera of this camera's turn group is streaming for its arm now (hub/camd.py)."""
    from hub import vision
    if not group:
        return False
    try:
        streaming = json.loads((vision.FRAMES/f'{group}.turn.json').read_text()).get('streaming') or {}
    except (OSError, ValueError):
        return False
    return streaming.get('name') not in (None, name) and time.time()-float(streaming.get('beat_s', 0)) < 3.0


def snapshot_all(*, arm=None, cameras=None, output=None, regions=None, member=None):
    """Capture configured live views and publish one sheet plus original images.

    Explicit cameras are required: missing/stale frames fail the call. With no
    selection, discover live brokers and record unavailable cameras. No motion.
    Regions are optional normalized RAW-image boxes keyed by camera name.
    """
    from hub import identity, registry, vision
    from hub.motion import Arm
    started = time.perf_counter()
    called = time.time()
    member = member or identity.current_member() or 'operator'
    if Path(member).name != member or member in ('.', '..'):
        raise ValueError('Invalid member name')
    configured = {v['name']: v for v in registry.devices()['cameras'].values()}
    unavailable = []
    chosen = set(cameras or [])
    if cameras is None:
        cameras = []
        # with an arm: every camera that sees its table, calibrated or not (looking needs no calibration;
        # 2026-12-02: agents looked through two of the four cameras on their table); else every camera
        candidates = list(configured)
        if arm is not None:
            try:
                arm_name = arm if isinstance(arm, str) else getattr(arm, 'name', '')
                table = {a['name']: a.get('table') for a in registry.arms()}.get(arm_name)
                seeing = registry.cameras_seeing([table]) if table else []
                candidates = [c for c in candidates if c in seeing] or candidates
            except Exception:                              # noqa: BLE001 - fall back to every camera
                pass
        for name in candidates:
            try:
                meta = json.loads((vision.FRAMES/f'{name}.json').read_text())
                # a camera that takes turns gives a frame every few seconds: it is waited for below, not dropped
                limit = TURN_WAIT_S if configured[name].get('turn_group') else 2
                if meta.get('error') or not 0 <= time.time()-meta['unix_s'] < limit:
                    raise ValueError('not publishing fresh frames')
            except (OSError, ValueError, KeyError) as exc:
                unavailable.append({'camera': name, 'reason': str(exc)})
            else:
                cameras.append(name)
    cameras = list(cameras)
    if not cameras or len(set(cameras)) != len(cameras) or set(cameras)-configured.keys():
        raise ValueError('Select distinct configured cameras; at least one must be live')
    # The hands' own views go with every look at an arm's table, even when cameras are named, and come first
    # (operator, 2026-12-07: "make sure the wrist cameras are looked at"; that day's run named front, side and
    # orbbec in all 72 of its looks and never saw the cable that pulled the blue rack over).
    wrists = {}
    if arm is not None:
        try:
            arm_name = arm if isinstance(arm, str) else getattr(arm, 'name', '')
            table_of = {a['name']: a.get('table') for a in registry.arms()}
            for name, cfg in configured.items():
                owner = cfg.get('wrist_of')
                if owner and table_of.get(owner) and table_of.get(owner) == table_of.get(arm_name) \
                        and name not in {u['camera'] for u in unavailable}:
                    wrists[name] = owner
        except Exception:                                  # noqa: BLE001 - the fixed views still come
            wrists = {}
        own = sorted(wrists, key=lambda n: (wrists[n] != arm_name, wrists[n]))
        cameras = own+[c for c in cameras if c not in wrists]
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

    rgb_only = []

    def read(name):
        turns = bool(configured[name].get('turn_group'))
        if turns:
            try:
                next_turn(name, called)
            except RuntimeError as exc:
                if name in chosen:
                    raise
                unavailable.append({'camera': name, 'reason': str(exc)})
                return None
        try:
            frame = vision.snapshot(name)
        except RuntimeError as exc:
            # an RGB-only camera not calibrated yet (partnerlab's USB cameras, 2026-11-07) is still
            # worth looking at; before, one such camera made the whole review fail
            if "no intrinsics" not in str(exc):
                raise
            frame = vision.rgb_snapshot(name)
            rgb_only.append(name)
        if (frame.unix_s < called) if turns else not 0 <= frame.age_s < 2:
            raise RuntimeError(f'Stale {name} frame')
        return frame

    with ThreadPoolExecutor(max_workers=min(8, len(cameras))) as pool:
        frames = [f for f in pool.map(read, cameras) if f is not None]
    if not frames:
        raise ValueError('No camera gave a frame; see unavailable cameras')
    after = robot.state() if robot else None
    change = float(np.max(np.abs(np.asarray(after['q_rad'])-before['q_rad']))) if robot else None
    stationary = change <= .0015 if change is not None else None
    tool_axis = robot.tool_axis().tolist() if robot else None
    # an SO-101 profile has no 'frame' block (its API models the arm in the URDF base frame, z = pan axis):
    # snapshot_all raised KeyError 'frame' for the partnerlab session on 2026-11-09
    vertical = ((robot.profile.get('frame') or {}).get('vertical_m') or [0.0, 0.0, 1.0]) if robot else None
    result = dict(kind='stationary_multicamera_RGB_review', before=before, after=after,
                  frames=[], hardware_motion=False, unavailable_cameras=unavailable,
                  max_joint_change_rad=change, stationary=stationary,
                  timestamp_span_s=max(f.unix_s for f in frames)-min(f.unix_s for f in frames),
                  rgb_only_cameras=sorted(rgb_only),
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
        extra = {} if getattr(frame, 'confidence', None) is None else {'confidence': frame.confidence}
        np.savez_compressed(observation/'frame.npz', rgb=frame.rgb, depth=frame.depth,
                            intrinsics=[frame.fx, frame.fy, frame.cx, frame.cy], **extra)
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
        draw.text((left, 8), f"{name} = {wrists[name]}'s hand (wrist camera)" if name in wrists
                  else f'{name} | overview (reduced)', fill='black')
        draw.text((left, 26), f'frame {stamp:.3f} | stationary={stationary}', fill='black')
        sheet.paste(overview, (left, 55))
        if detail:
            draw.text((left, overview_height+5), 'Reviewed region | original pixels', fill='black')
            sheet.paste(detail, (left, overview_height+30))
    sheet.save(output/'snapshot.png')
    sheet.save(published/f'{prefix}.png')
    closing = {}
    for f in result['frames']:                           # the pads' closing line and a scale, where the hand is calibrated
        if f['camera'] in wrists:
            try:
                from hub import apitree
                drawn = apitree.unit_module("see/wrist-views", "wristview").draw(f['image'], f['camera'], wrists[f['camera']])
                if drawn:
                    closing[wrists[f['camera']]] = drawn
            except Exception:                            # noqa: BLE001 - the picture is given as it is
                pass
    result['wrist_views'] = {wrists[f['camera']]: f['image'] for f in result['frames'] if f['camera'] in wrists}
    if closing:
        result['wrist_closing_line'] = {**closing, 'note': 'drawn on the wrist picture: the line the pads close on, the two '
                                        'fingertips for the present opening (red rings), ticks every 10 mm at the pads\' depth. A '
                                        'thing is between the pads only if it lies on the line between the rings and looks as '
                                        'large as its size says on those ticks; larger means nearer than the pads, smaller farther.'}
    if result['wrist_views']:                            # operator 2026-12-07: where these pictures and reality differ
        result['wrist_views_note'] = (
            'A wrist picture looks along the fingers and has no depth: a thing seen between them may be beside or '
            'short of the pads (2026-12-07: a close on a cap that looked between the fingers met nothing). Before '
            'closing, find it between the pads in a view across the fingers (the other hand\'s wrist camera, a fixed '
            'camera from the side), and let the measured width decide. Cables behind the hand are not in it. '
            'api/see/WRIST_VIEWS.md')
    result['snapshot'] = dict(image=str(output/'snapshot.png'),
        url=f'{registry.MONITOR_URL}/analysis/{member}/{prefix}.png',
        source=str(output/'report.json'), originals=[f['raw'] for f in result['frames']],
        overview_reduced=True, regions=regions, compose_s=time.perf_counter()-compose_start)
    result['elapsed_s'] = time.perf_counter()-started
    (output/'report.json').write_text(json.dumps(result, indent=2)+'\n')
    return result
