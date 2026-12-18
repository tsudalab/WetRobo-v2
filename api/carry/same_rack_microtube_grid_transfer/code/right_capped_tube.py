"""Reviewed cap-righting phases through existing hub APIs, 2026-12-02.

Reuse audit: carry/grasp Start here and find_api selected this existing unit,
triangulate_reviewed_point, and Arm.move_path. These lower APIs do the work.
multiview-snapshot is used by the caller through MCP snapshot_all after a phase,
because publication belongs to the hub and shell writes are workspace-only.
Targets, closing axes and object directions are current run inputs. No hub
configuration or calibration is changed. Image review establishes grasp/support.
"""
import argparse
import contextlib
import json
import sys
import time
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

WORK = next(p for p in Path(__file__).resolve().parents if (p/'AREAS.json').exists())
sys.path.insert(0, str(WORK/'cap/cap_rotation'))

def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, default=lambda x: x.tolist())+'\n')

def measure_lying_objects(config, output):
    """First scene measurement: upright masks and references in all requested views.

    Reuse audit 2026-12-08: marks/locate and tip-in-cameras own segmentation
    and geometry. This composes those lower APIs when raw image rotation makes
    semantic detection fail. Height is a caller-supplied hypothesis. No motion.
    """
    sys.path.insert(0, str(Path(config['hub_root'])/'api/see/tip-in-cameras'))
    import tip_in_cameras as tic
    cameras = config.get('cameras') or [config['camera']]
    frames = tic.scene(cameras)
    references = dict(config.get('table_references', {}))
    for key, label in [('expected_table_xy', 'start hypothesis'), ('target_table_xy', 'TARGET')]:
        if key in config:
            references.setdefault(label, [*config[key], config['height_m']])
    cfg = dict(config, table_references=references)
    if 'cameras' not in config:
        return _measure_lying_frame(cfg, output, frames[config['camera']])
    views = {}
    for camera in cameras:
        folder = Path(output)/camera; folder.mkdir(parents=True, exist_ok=True)
        views[camera] = _measure_lying_frame(dict(cfg, camera=camera), folder, frames[camera])
    return dict(views=views, hardware_motion=False,
                note='Review object identity and supplied reference locations together; no matches is not proof of absence.')


def _measure_lying_frame(config, output, frame):
    """Measure one already-captured frame; caller batches acquisition, no actuators."""
    from hub import segment
    from PIL import Image, ImageDraw
    import tip_in_cameras as tic
    camera = config['camera']
    upright = Image.fromarray(frame.rgb).rotate(-tic._rotation(camera), expand=True)
    if config.get('box'):
        box = np.asarray(config['box'])*np.tile(upright.size, 2)
        found = segment.segment(np.asarray(upright), box=box.tolist())
    else:
        found = segment.segment_text(np.asarray(upright), config['text'],
                                     threshold=config.get('threshold', .3))
    draw = ImageDraw.Draw(upright)
    if config.get('table_references'):
        from hub.calibrate_tip import TableFrame
        from hub.motion import Arm
        tf = TableFrame(Arm(config['arm']))
        for name, xyz in config['table_references'].items():
            uv = tic.project(tic.transform(camera, config['arm']), frame, tf.robot(*xyz))
            x, y = np.asarray(tic.to_upright(camera, frame, *uv, scale=1.))*upright.size
            draw.ellipse((x-8,y-8,x+8,y+8), outline='blue', width=2)
            draw.text((x+10,y), name, fill='blue')
    rows = []
    size = np.asarray(upright.size, float)
    for mask, score in zip(found['masks'], found['scores']):
        yy, xx = np.nonzero(mask)
        if len(xx) < 20:
            continue
        axis = tic.long_axis(mask)
        centre = np.array([xx.mean(), yy.mean()])
        measured = [tic.point_on_table(config['arm'], camera, p/size,
                    config['height_m'], frame=frame, scale=1.)
                    for p in [centre, *map(np.asarray, axis['ends_px'])]]
        row = dict(number=len(rows)+1, score=float(score), **measured[0],
                   ends_m=[p['point_m'] for p in measured[1:]],
                   elongation=axis['elongation'])
        row['length_m'] = float(np.linalg.norm(np.subtract(*row['ends_m'])))
        if 'target_table_xy' in config:
            row['target_distance_m'] = float(np.linalg.norm(
                np.asarray(row['table_m'][:2])-config['target_table_xy']))
        rows.append(row)
        crop = upright.crop((max(0,int(xx.min())-20),max(0,int(yy.min())-20),
                             min(upright.width,int(xx.max())+20),min(upright.height,int(yy.max())+20)))
        detail = Path(output)/('detail%d.png' % row['number'])
        crop.resize((crop.width*4,crop.height*4)).save(detail)
        row['detail'] = str(detail)
        draw.rectangle((int(xx.min()),int(yy.min()),int(xx.max()),int(yy.max())), outline='red', width=2)
        draw.text(tuple(centre), str(row['number']), fill='red')
    path = Path(output)/'marked.png'; upright.save(path)
    return dict(marks=rows, image=str(path), frame_unix_s=frame.unix_s,
                height_hypothesis_m=config['height_m'])

def measure(hub_root, arm, points, output):
    """Call shared triangulation for named current normalized RAW landmarks."""
    from triangulate_reviewed_point import triangulate_reviewed_point
    results={}
    for name, cameras in points.items():
        selections=output/f'{name}-selection.json'
        save(selections,dict(cameras={c:dict(point=p,review=name+' selected in both current images') for c,p in cameras.items()}))
        results[name]=triangulate_reviewed_point(hub_root=hub_root,arm=arm,
            selections=selections,output=output/name)
    return results

def rack_deck_plane(config):
    """Read the named rack's plane through the existing rack API; no depth fit.

    Reuse audit 2026-12-05: see/rack-holes already owns rack facts and the arm's
    table reference. The failed left-table approach measured through its holes.
    This supplies measurement provenance, not a contact or reach certificate.
    """
    racks = rack_holes(config)
    facts = racks.facts(config['rack'])
    up, table_up = racks.arm_table(config['arm'])
    height = table_up + facts['deck_height_mm'] / 1000.
    return dict(normal=up, point=up * height, facts=facts,
                provenance=f"rack registry {config['rack']}; recorded deck height and runtime arm table reference")


def plane_correspondence(config,output):
    """Project a selected landmark using a supplied plane into another view.

    Reuses hub.vision.ray_to_plane and accepted arm-specific to_robot transforms;
    the projected pixel is a correspondence hypothesis for visual review.
    """
    from hub import vision
    from PIL import Image,ImageDraw
    deck = rack_deck_plane(config) if config.get('rack') else None
    normal=np.asarray(deck['normal'] if deck else config['plane_normal'],float);normal/=np.linalg.norm(normal)
    plane_point=np.asarray(deck['point'] if deck else config['plane_point_m'],float)
    camera=config['source_camera'];f=vision.snapshot(camera)
    basis=vision.to_robot(camera,np.vstack([np.zeros(3),np.eye(3)]),arm=config['arm'])
    origin=basis[0];rotation=(basis[1:]-origin).T
    plane=dict(normal=(rotation.T@normal).tolist(),offset_m=float(normal@(origin-plane_point)))
    uv=np.asarray(config['source_pixel'])*[f.rgb.shape[1]-1,f.rgb.shape[0]-1]
    point_camera=vision.ray_to_plane(f,plane,*uv)
    point=vision.to_robot(camera,np.array([point_camera]),arm=config['arm'])[0]
    target=config['target_camera'];g=vision.snapshot(target)
    basis=vision.to_robot(target,np.vstack([np.zeros(3),np.eye(3)]),arm=config['arm'])
    xyz=(basis[1:]-basis[0])@(point-basis[0])
    pixel=np.array([g.fx*xyz[0]/xyz[2]+g.cx,g.fy*xyz[1]/xyz[2]+g.cy])
    for name,frame,xy in [(camera,f,uv),(target,g,pixel)]:
        im=Image.fromarray(frame.rgb);draw=ImageDraw.Draw(im);u,v=xy
        draw.ellipse((u-7,v-7,u+7,v+7),outline='red',width=2)
        im.save(output/f'{name}-plane-review.png')
    return dict(point_robot_m=point.tolist(),target_raw_pixel=pixel.tolist(),
        plane=dict(normal_robot=normal.tolist(), point_robot_m=plane_point.tolist(),
                   provenance=deck['provenance'] if deck else config.get('plane_provenance', 'hypothesis: supplied plane, not independently measured')),
        hypothesis='Projected correspondence only; inspect the same physical landmark in both views.',
        landmark_identity_verified=False)

def measure_depth_points(config, output):
    """Measure reviewed opaque landmarks via hub vision; single-view surface hypotheses.

    Reuse audit 2026-12-02: find_api selected hub.vision.point_at/to_robot.
    A named rack uses its recorded deck plane by default, retaining raw depth
    only as diagnostic evidence. Select deck/rim points only in that mode;
    tube caps and bodies need their own surface or stereo measurement.
    Retains each window measurement and marked original; adds no motion checks.
    """
    from hub import vision
    from PIL import Image, ImageDraw
    result = {}
    deck = rack_deck_plane(config) if config.get('rack') else None
    for camera, points in config['depth_points'].items():
        frame = vision.snapshot(camera)
        if deck:
            basis = vision.to_robot(camera, np.vstack([np.zeros(3), np.eye(3)]), arm=config['arm'])
            origin = basis[0]; rotation = (basis[1:] - origin).T
            plane = dict(normal=(rotation.T @ deck['normal']).tolist(),
                         offset_m=float(deck['normal'] @ (origin - deck['point'])))
        im = Image.fromarray(frame.rgb); draw = ImageDraw.Draw(im)
        for name, uv in points.items():
            pixel = np.asarray(uv) * [frame.rgb.shape[1]-1, frame.rgb.shape[0]-1]
            readings = []
            for window in (0, 1, 2):
                row = vision.point_at(frame, *pixel, window=window)
                if row.get('point_m') is not None:
                    row['point_robot_m'] = vision.to_robot(camera, np.array([row['point_m']]), arm=config['arm'])[0].tolist()
                readings.append(dict(window=window, **row))
            result[name] = dict(camera=camera, pixel=pixel.tolist(), frame_s=frame.unix_s, readings=readings,
                                limitation='Observed surface depth, not independently verified object centre')
            if deck:
                point_camera = vision.ray_to_plane(frame, plane, *pixel)
                point = vision.to_robot(camera, np.array([point_camera]), arm=config['arm'])[0]
                result[name].update(point_robot_m=point.tolist(), measurement_method='recorded_rack_deck_plane',
                    rack=config['rack'], rack_facts=deck['facts'], plane_provenance=deck['provenance'],
                    landmark_identity_verified=False,
                    limitation='Ray/recorded-deck hypothesis. Raw depth may mix deck and table through holes; it is diagnostic only. This does not establish rim contact or cable clearance.')
                folder = output/camera/name; folder.mkdir(parents=True, exist_ok=True)
                result[name]['target_report'] = str(folder/'report.json')
                save(folder/'report.json', result[name])
            u,v=pixel;draw.ellipse((u-5,v-5,u+5,v+5),outline='red',width=2);draw.text((u+7,v),name,fill='red')
        im.save(output/f'{camera}-depth-review.png')
    return result

def endpoint_hypotheses(config, output):
    """Project both ray/length endpoint hypotheses for an occluded tube end.

    Reuses hub vision transforms as plane_correspondence does. Lengths remain
    explicit hypotheses; returned projections require image review, not calibration.
    """
    from hub import vision
    from PIL import Image, ImageDraw
    frames={c:vision.snapshot(c) for c in config['cameras']}
    transforms={c:vision.to_robot(c,np.vstack([np.zeros(3),np.eye(3)]),arm=config['arm']) for c in frames}
    camera=config['endpoint_camera'];f=frames[camera]
    uv=np.asarray(config['endpoint_pixel'])*[f.rgb.shape[1]-1,f.rgb.shape[0]-1]
    b=transforms[camera];origin=b[0];R=(b[1:]-origin).T
    ray=R@np.array([(uv[0]-f.cx)/f.fx,(uv[1]-f.cy)/f.fy,1.]);ray/=np.linalg.norm(ray)
    cap=np.asarray(config['observed_cap_m']);d=origin-cap
    along=-float(d@ray);closest=origin+along*ray
    rows=[]
    for length in config['length_hypotheses_m']:
        discr=length**2-float((closest-cap)@(closest-cap))
        if discr<0:continue
        for sign in (-1,1):
            point=origin+(along+sign*np.sqrt(discr))*ray
            row=dict(length_hypothesis_m=length,point_m=point.tolist(),pixels={})
            for c,g in frames.items():
                b=transforms[c];xyz=(b[1:]-b[0])@(point-b[0])
                row['pixels'][c]=[float(g.fx*xyz[0]/xyz[2]+g.cx),float(g.fy*xyz[1]/xyz[2]+g.cy)]
            rows.append(row)
    for c,f in frames.items():
        im=Image.fromarray(f.rgb);draw=ImageDraw.Draw(im)
        for i,row in enumerate(rows):
            u,v=row['pixels'][c];draw.ellipse((u-4,v-4,u+4,v+4),outline='red',width=2);draw.text((u+5,v),str(i),fill='red')
        im.save(output/f'{c}-hypotheses.png')
    return dict(hypotheses=rows,closest_ray_distance_m=float(np.linalg.norm(closest-cap)))

def rotation_for_grasp(down, closing, site_in_link6, mount_rotation_deg=0.,
                       reference='mounted_y'):
    """Align the mounted finger travel with closing, using runtime tool geometry.

    Reuse audit: hub.clearance.link6_pose applies the recorded z mounting angle;
    tool_parts translates the fingers along that mounted frame's y direction.
    unmounted_x is an explicit compatibility mode for historical run configs.
    """
    z=np.array(down,dtype=float,copy=True); z/=np.linalg.norm(z)
    x=np.array(closing,dtype=float,copy=True); x-=z*np.dot(x,z); x/=np.linalg.norm(x)
    if reference=='unmounted_x':
        link6=np.column_stack((x,np.cross(z,x),z))
    else:
        # Physical closing is y, so physical x = y cross z.
        mounted=np.column_stack((np.cross(x,z),x,z))
        link6=mounted @ Rotation.from_euler('z',-mount_rotation_deg,degrees=True).as_matrix()
    return link6 @ Rotation.from_euler('xyz',site_in_link6).as_matrix()

def execution_summary(result):
    """Expose native outcomes and measured progress without adding motion policy."""
    fields=('status','reached','at_zero','within_tolerance','motion_commanded',
            'worst_joint_error_rad','residual_mm','rotation_error_deg','contacts',
            'contact','error','elapsed_s','grip','stream')
    steps = list(result.get('steps', []))
    # Reviewed seat stores the native receipt as move, not in steps. Its
    # insertion_attempted wrapper status must not hide an actual contact stop.
    if isinstance(result.get('move'), dict):
        steps.append(result['move'])
    receipts=[{k:step[k] for k in fields if k in step}
              for step in steps if isinstance(step,dict)]
    # The microtube CLI prints only this summary. A caught exception must not
    # disappear merely because no native step returned (2026-12-10 cap hover).
    out=dict(native_receipts=receipts,task_success_verified=False)
    out.update(receipt_fields(result, ('phase', 'dry_run', 'status', 'error',
                                      'motion_commanded', 'state_read_error')))
    plan = result.get('plan')
    if isinstance(plan, dict):
        out['plan'] = {k: plan[k] for k in ('valid', 'motion_commanded') if k in plan}
        out['plan']['stages'] = [receipt_fields(stage, (
            'position_residual_m', 'rotation_error_deg', 'axis_error_deg', 'valid'))
            for stage in plan.get('stages', [])]
    # Keep native exception evidence separate: dispatch may have occurred even
    # when steps is empty. Never infer motion_commanded=False from empty receipts.
    if isinstance(result.get('motion_report'), dict):
        out['exception_receipt'] = receipt_fields(result['motion_report'], fields)
    if result.get('before_geometry') and result.get('geometry'):
        start=np.asarray(result['before_geometry']['jaw_point_m'],float)
        end=np.asarray(result['geometry']['jaw_point_m'],float)
        up=np.asarray(result['vertical_m'],float)
        delta=end-start
        out['jaw_displacement_m']=delta.tolist()
        out['jaw_rise_m']=float(delta@up)
        out['jaw_lateral_travel_m']=float(np.linalg.norm(delta-up*(delta@up)))
    before=result.get('before',{}).get('q_rad')
    after=result.get('after',{}).get('q_rad')
    stages=result.get('plan',{}).get('stages',[])
    if before is not None and after is not None:
        out['measured_joint_change_rad']=(np.asarray(after)-before).tolist()
        if stages and stages[-1].get('q') is not None:
            goal=np.asarray(stages[-1]['q'])
            out['planned_joint_change_rad']=(goal-before).tolist()
            out['final_joint_error_rad']=(goal-after).tolist()
    return out

def upright_turn(body, up, yaw_deg=0.):
    """Rotate a measured cap-to-tip vector downward, with free upright yaw."""
    body=np.asarray(body,float);body=body/np.linalg.norm(body)
    up=np.asarray(up,float);up=up/np.linalg.norm(up)
    target=-up;cross=np.cross(body,target);length=np.linalg.norm(cross)
    if length < np.finfo(float).eps*8:
        if np.dot(body,target)>0:
            turn=np.eye(3)
        else:
            basis=np.eye(3)[np.argmin(np.abs(body))]
            axis=np.cross(body,basis);axis/=np.linalg.norm(axis)
            turn=Rotation.from_rotvec(axis*np.pi).as_matrix()
    else:
        turn=Rotation.from_rotvec(cross/length*np.arctan2(length,np.dot(body,target))).as_matrix()
    return Rotation.from_rotvec(up*np.deg2rad(yaw_deg)).as_matrix()@turn


def receipt_fields(receipt, fields):
    """Select concise stdout fields; keep full native errors in the saved report."""
    selected = {k: receipt[k] for k in fields if k in receipt}
    if 'error' in selected:
        error = str(selected['error'])
        # Native exceptions sometimes embed the entire IK plan after the reason.
        reason = error.split(': {', 1)[0].splitlines()[0] if error else error
        selected['error'] = reason[:240]
        if selected['error'] != error:
            selected['error_detail'] = 'Full error in report.json; --verbose prints it.'
    return selected


def print_motion_receipt(result, output):
    """Print native outcomes first; complete state and plans stay in report.json.

    The December 8 return attempt repeatedly lost the useful part of long
    stdout to head/tail truncation. This changes reporting only, not execution.
    """
    print('report=' + str(Path(output)/'report.json'))
    print(json.dumps(receipt_fields(result, ('phase', 'dry_run', 'status', 'error')), default=str))
    fields = ('status', 'reached', 'at_zero', 'motion_commanded', 'residual_mm',
              'rotation_error_deg', 'worst_joint_error_rad', 'error', 'grip')
    summary = result.get('execution_summary', execution_summary(result))
    for receipt in summary.get('native_receipts', []):
        print(json.dumps(receipt_fields(receipt, fields), default=str))
    if result.get('after'):
        print(json.dumps({'gripper_ratio': result['after'].get('gripper_ratio')}))
    if 'closing_axis_robot' in result:
        print(json.dumps({'closing_axis_robot': result['closing_axis_robot']}))
    if 'mounted_geometry_error' in result:
        print(json.dumps({'mounted_geometry_error': result['mounted_geometry_error']}))
    if 'jaw_rise_m' in summary:
        print(json.dumps({k:summary[k] for k in
                          ('jaw_rise_m','jaw_lateral_travel_m','jaw_displacement_m')}))
    if 'hold_elapsed_s' in result:
        print(json.dumps({'hold_elapsed_s':result['hold_elapsed_s']}))
    if 'return_pose' in result:
        print(json.dumps({'return_pose':result['return_pose']}))
    plan = result.get('plan', {})
    if plan:
        print(json.dumps({'plan_valid': plan.get('valid')}))
        for index, stage in enumerate(plan.get('stages', [])):
            print(json.dumps({'stage': index, **{k: stage.get(k) for k in
                ('valid', 'position_residual_m', 'rotation_error_deg')}}))

def tip_at_insertion(hole,up,body,insertion_m):
    """Keep the tube axis through the hole while seating along a tilted axis."""
    body=np.asarray(body,float);up=np.asarray(up,float);up/=np.linalg.norm(up)
    return np.asarray(hole,float)+body*insertion_m/(-np.dot(body,up))

def rack_holes(config):
    """The see/rack-holes unit: this tree's copy (a workspace's, or the common tree's), else the hub's common one."""
    for base in (WORK, Path(config['hub_root'])/'api'):
        unit = base/'see'/'rack-holes'
        if (unit/'rack_holes.py').is_file():
            sys.path.insert(0, str(unit))
            import rack_holes
            return rack_holes
    raise FileNotFoundError('see/rack-holes is in neither this tree nor the hub\'s api/')

def free_holes(config, output):
    """Which rack holes the held object fits and nothing stands in (see/rack-holes), moving nothing.

    Added 2026-12-02 after the second tube on the left table was pushed at a small hole of the blue rack for
    half an hour: the rack has two hole sizes and nothing said which. config: arm, object_dia_mm, rack
    (default blue_rack), cameras (default: every camera calibrated for the arm). The report's `free` holes
    carry centre_m (on the top deck) for `hole_m` of place_tip, and a picture to look at first.
    """
    sys.path.insert(0,config['hub_root'])
    racks=rack_holes(config)
    facts = None
    if config.get('rack_image_regions'):
        facts = dict(racks.facts(config.get('rack','blue_rack')))
        facts['image_regions'] = config['rack_image_regions']
    # Accept the lower rack API's public spelling as well as the carry config's.
    # Keep explicit object_dia_mm authoritative; never guess a tube diameter.
    diameter = config['object_dia_mm'] if 'object_dia_mm' in config else config['diameter_mm']
    return racks.free_holes(float(diameter),config['arm'],config.get('rack','blue_rack'),
                            config.get('cameras'),rack_facts=facts)

def check_insertion(config, output):
    """Before letting go in a hole: is the held tube really down in it? Measures, moves nothing.

    Added 2026-12-02: the second tube was let go twice resting a few millimetres into a hole, on its rim,
    and fell both times. config: hub_root, arm, hole (one entry of free_holes' `free`, or centre_m, up and
    dia_mm of the hole), points {'held_top': {camera: [u, v]}, 'held_body': {camera: [u, v]}} (the centre of
    the cap's top and a point on the body's axis just above the deck, picked in two current images),
    length_mm (from the picked top point to the tube's bottom), object_dia_mm, optional min_depth_mm.
    Prefer points held_top and held_tip when both endpoints are visible: they
    measure length and axis directly, so held_body and length_mm are unnecessary.
    Returns see/rack-holes insertion(): verdict in / shallow / above / outside, the depth below the deck,
    where the axis meets the deck, the tilt, and advice. The caller decides whether to open (release).
    """
    sys.path.insert(0,config['hub_root'])
    measured=measure(config['hub_root'],config['arm'],config['points'],output)
    return insertion_from_measurements(config, measured)


def insertion_from_measurements(config, measured):
    """Review current stereo landmarks, preferring a visible tip over nominal length.

    Reuse audit 2026-12-08: delegates geometry to see/rack-holes.insertion.
    Accepts triangulate_reviewed_point or tip-in-cameras receipts from the same
    seated observation. A visible tip supplies both axis and measured length;
    otherwise held_body and the caller's length_mm retain the existing behavior.
    No capture or motion. Last physical evidence: arm4 front-2 seating, 2026-12-08;
    this extraction of that calculation still requires a subsequent bench trial.
    """
    racks=rack_holes(config)
    def point(name):
        row=measured[name]
        return row['point_robot_m'] if 'point_robot_m' in row else row['point_m']
    axis_point='held_tip' if 'held_tip' in measured else 'held_body'
    top=point('held_top');body=point(axis_point)
    length=(float(np.linalg.norm(np.asarray(top)-body)*1000)
            if axis_point == 'held_tip' else float(config['length_mm']))
    hole=dict(config['hole']);hole.setdefault('up',config.get('up'))
    if hole.get('up') is None:
        hole['up']=racks.arm_table(config['arm'])[0].tolist()
    verdict=racks.insertion(hole,top,body,length,config.get('object_dia_mm'),
                            min_depth_mm=config.get('min_depth_mm'))
    return dict(insertion=verdict,top_m=top,body_m=body,hole=hole,
                length_mm=length, insertion_axis_point=axis_point,
                length_source='measured_top_to_tip' if axis_point == 'held_tip' else 'config',
                measurements=measured,
                ray_distance_m={k:measured[k].get('ray_distance_m') for k in ('held_top',axis_point)})

def _plan_cost(plan):
    """(not reached, largest joint change summed over the stages + degrees off the asked rotation / 10)."""
    if not plan.get('valid'):
        return (1, 0.)
    q = np.asarray(plan['start_q_rad'], float); travel = 0.
    for stage in plan['stages']:
        travel += float(np.max(np.abs(np.asarray(stage['q']) - q))); q = np.asarray(stage['q'])
    return (0, round(travel + float(plan['stages'][-1].get('rotation_error_deg', 0.))/10, 3))


SEAT_TRIES = 3           # insert-and-check rounds before giving up holding the tube above the hole
SEAT_CLEARANCE_M = 0.03  # how far above the deck the bottom starts each round, and how far it rises between rounds


def _seat_check(robot, config, racks, hole, held, output):
    """Where the held tube is now: its cap top followed in the cameras, else the arm's own estimate."""
    from hub import vision
    from PIL import Image, ImageDraw
    q = robot.q(); pose = robot._fk_pose(q)
    p = np.asarray(pose.translation()); R = np.asarray(pose.rotation().as_matrix())
    top_arm = p + R @ held['top_l']; down = R @ held['down_l']
    views, found = {}, {}
    for camera, (before_rgb, before_uv) in held['views'].items():
        try:
            frame = vision.snapshot(camera)
            near = racks.project(camera, config['arm'], top_arm, frame)
            seen = racks.follow(before_rgb, before_uv, frame.rgb, near)
        except Exception as exc:                          # noqa: BLE001 - another camera may still see it
            views[camera] = dict(error=f'{type(exc).__name__}: {exc}'); continue
        views[camera] = dict(predicted_px=near, **seen)
        picture = Image.fromarray(frame.rgb); draw = ImageDraw.Draw(picture)
        draw.ellipse((near[0]-8, near[1]-8, near[0]+8, near[1]+8), outline='yellow', width=2)
        if seen['uv'] is not None:
            u, v = seen['uv']
            draw.ellipse((u-8, v-8, u+8, v+8), outline='lime' if seen['score'] >= racks.FOLLOW_MIN_SCORE else 'red', width=3)
        draw.text((8, 8), f"cap top: yellow = where the arm puts it, green = found (score {seen['score']})", fill='yellow')
        path = output/f'{camera}.png'; picture.save(path); views[camera]['picture'] = str(path)
        if seen['uv'] is not None and seen['score'] >= racks.FOLLOW_MIN_SCORE:
            found[camera] = (frame, seen['uv'])
    top_seen = racks.triangulate(found, config['arm']) if len(found) >= 2 else None
    top = np.asarray(top_seen['point_m']) if top_seen else top_arm
    length = float(config['length_mm'])
    kwargs = dict(object_dia_mm=config.get('object_dia_mm'), min_depth_mm=config.get('min_depth_mm'))
    out = dict(by='cameras' if top_seen else 'arm (the cap top was not found in two cameras)',
               insertion=racks.insertion(hole, top, top + down*0.03, length, **kwargs),
               by_arm=racks.insertion(hole, top_arm, top_arm + down*0.03, length, **kwargs),
               top_arm_m=top_arm.tolist(), views=views)
    if top_seen:
        out['top_seen_m'] = top_seen['point_m']; out['ray_distance_mm'] = top_seen['ray_distance_mm']
        out['slip_m'] = (top - top_arm).tolist()   # the tube moved in the fingers by this much
    return out


def placement_path(robot, config, output, up):
    """Measure the current tip and translate it to the selected hole.

    A visible held_tip takes precedence over an inferred endpoint. Reuses
    measure and tip_at_insertion; no stored flange-return pose or yaw search.
    """
    measurements=measure(config['hub_root'],config['arm'],config['points'],output)
    result=dict(measurements=measurements)
    if 'held_tip' in measurements:
        tip=np.asarray(measurements['held_tip']['point_robot_m'])
    else:
        top=np.asarray(measurements['held_top']['point_robot_m'])
        body=np.asarray(measurements['held_body']['point_robot_m'])-top
        tip=top+body/np.linalg.norm(body)*float(config['tip_length_mm'])/1000
        result['inferred_tip_m']=tip.tolist()
    # Reuse audit: find_api on measured rack insertion correction returned this
    # unit and rack-holes. A reviewed local command offset is a hypothesis;
    # retain the measured hole for the independent insertion check.
    command_hole=np.asarray(config['hole_m'])+np.asarray(config.get('placement_offset_m',[0.,0.,0.]))
    result['command_hole_m']=command_hole.tolist()
    result['placement_offset_m']=config.get('placement_offset_m',[0.,0.,0.])
    delta=command_hole-tip
    origin=np.asarray(robot.ee())
    points=[origin+delta+config['entry_clearance_m']*up,
            origin+delta-config['insertion_m']*up]
    if config.get('insertion_body_direction') is not None:
        body=np.asarray(config['insertion_body_direction'],float)
        points=[origin+tip_at_insertion(command_hole,up,body,depth)-tip
                for depth in (-config['entry_clearance_m'],config['insertion_m'])]
    if config.get('start_lift_m'):
        points.insert(0,origin+float(config['start_lift_m'])*up)
    return points,result


def seat(robot, config, output, up, dry_run=False):
    """Default to measured insertion at current orientation; return for release review.

    Reuses the place_tip path that worked on 2026-12-03. The experimental
    tracker/retry/automatic-release loop remains opt-in with seat_mode=tracked.
    The default does not interpret template matches as tube identity.
    """
    if config.get('seat_mode', 'reviewed') == 'tracked':
        return tracked_seat(robot,config,output,up,dry_run)
    placement=dict(config)
    placement['hole_m']=config['hole']['centre_m']
    placement.setdefault('entry_clearance_m',SEAT_CLEARANCE_M)
    if 'insertion_m' not in placement:
        deck=config['hole'].get('deck_height_mm')
        if deck is None:
            deck=rack_holes(config).facts(config.get('rack','blue_rack')).get('deck_height_mm')
        if deck is None:
            deck=.25*float(config['length_mm'])
        placement['insertion_m']=(deck-3.)/1000
    if 'held_tip' not in config['points']:
        placement.setdefault('tip_length_mm',config['length_mm'])
    points,out=placement_path(robot,placement,output,up)
    if config.get('entry_only'):
        points=points[:1]
    rotation=np.asarray(robot._fk_pose(robot.q()).rotation().as_matrix())
    out.update(seat_mode='reviewed',waypoints_m=[p.tolist() for p in points])
    out['plan']=robot.plan_path(points,tool_rotations=[rotation]*len(points))
    if dry_run:
        out['status']='planned'
    else:
        out['move']=robot.move_path(points,tool_rotations=[rotation]*len(points),
                                    duration_s=config.get('duration_s',7.))
        out['status']='insertion_attempted'
    out['next']='Review current tube/support images; use release when supported, or fresh tip/hole measurement for correction. No automatic opening or template correction was performed.'
    return out


def tracked_seat(robot, config, output, up, dry_run=False):
    """Put the held tube into a rack hole and let go only once it is in.

    One phase for insert -> check -> let go, or lift, re-aim and insert again. Added 2026-12-03: on the right
    table the check said "outside" twice, the tube was then moved to another hole and let go without a check,
    and it fell across the rack. config: hub_root, arm, token, hole (one entry of free_holes' `free`, with
    centre_m and dia_mm), points {'held_top': {camera: [u, v]}, 'held_body': {camera: [u, v]}} picked in two
    current images while the tube is held above the rack (as for check_insertion), length_mm (picked top to
    the tube's bottom; a 50 mL tube with its cap: about 115), object_dia_mm; optional insertion_m (how far
    below the deck to put the bottom; default the deck height less 3 mm), entry_clearance_m, tries,
    open_ratio (default 0.6), retreat_m (default 0.08), duration_s.

    Each round puts the bottom SEAT_CLEARANCE_M above the hole, lowers it along the tube's axis, then looks:
    the cap top picked before is followed in each camera (racks.follow) and triangulated; if fewer than two
    cameras find it, the arm's own estimate (the tube assumed fixed in the fingers) is used and the report
    says so. "in": open, rise retreat_m. Otherwise: rise, aim by the measured offset (and 5 mm deeper when it
    stopped short), again. After the last round the tube stays held, above the hole, with every picture.
    """
    racks = rack_holes(config)
    hole = dict(config['hole']); hole.setdefault('up', up.tolist())
    rack_facts = {}
    try:
        rack_facts = racks.facts(config.get('rack', 'blue_rack'))
    except Exception:                                    # noqa: BLE001 - only the default depth needs it
        pass
    hole.setdefault('deck_height_mm', rack_facts.get('deck_height_mm'))
    length = float(config['length_mm'])
    deck = hole.get('deck_height_mm') or 0.25*length
    depth = float(config.get('insertion_m', (deck - 3.)/1000))
    clear = float(config.get('entry_clearance_m', SEAT_CLEARANCE_M))
    centre = np.asarray(hole['centre_m'], float)
    first_dir = output/'held'; first_dir.mkdir()
    first = measure(config['hub_root'], config['arm'], config['points'], first_dir)
    top0 = np.asarray(first['held_top']['point_robot_m'], float)
    down0 = np.asarray(first['held_body']['point_robot_m'], float) - top0
    down0 /= np.linalg.norm(down0)
    pose = robot._fk_pose(robot.q())
    p0 = np.asarray(pose.translation()); R0 = np.asarray(pose.rotation().as_matrix())
    from PIL import Image
    held = dict(top_l=R0.T @ (top0 - p0), down_l=R0.T @ down0,
                views={row['camera']: (np.asarray(Image.open(first_dir/'held_top'/f"{row['camera']}-raw.png").convert('RGB')),
                                       row['pixel']) for row in first['held_top']['views']})
    out = dict(hole=hole, insertion_m=depth, entry_clearance_m=clear, rounds=[], measured_before=first)
    aim, deeper = np.zeros(3), 0.
    for attempt in range(int(config.get('tries', SEAT_TRIES))):
        pose = robot._fk_pose(robot.q())
        p = np.asarray(pose.translation()); R = np.asarray(pose.rotation().as_matrix())
        bottom = p + R @ (held['top_l'] + held['down_l']*length/1000)
        axis = R @ held['down_l']
        points = [p + clear*up] if attempt else []
        points += [p + tip_at_insertion(centre + aim, up, axis, -clear) - bottom,
                   p + tip_at_insertion(centre + aim, up, axis, depth + deeper) - bottom]
        round_ = dict(attempt=attempt, aim_mm=(aim*1000).round(1).tolist(), deeper_mm=round(deeper*1000, 1),
                      waypoints_m=[x.tolist() for x in points])
        out['rounds'].append(round_)
        if dry_run:
            round_['plan'] = robot.plan_path(points, tool_rotations=[R]*len(points))
            out['status'] = 'planned'
            return out
        round_['move'] = robot.move_path(points, tool_rotations=[R]*len(points),
                                         duration_s=config.get('duration_s', 7.))
        check_dir = output/f'check{attempt+1}'; check_dir.mkdir()
        check = _seat_check(robot, config, racks, hole, held, check_dir)
        round_['check'] = check
        save(output/'report.json', out)
        verdict = check['insertion']['verdict']
        if verdict == 'in':
            out['grip'] = robot.grip(float(config.get('open_ratio', .6)), duration_s=config.get('grip_duration_s'))
            pose = robot._fk_pose(robot.q())
            out['retreat'] = robot.move_path([np.asarray(pose.translation()) + float(config.get('retreat_m', .08))*up],
                                             tool_rotations=[np.asarray(pose.rotation().as_matrix())],
                                             duration_s=config.get('duration_s', 7.))
            out['status'] = 'seated'
            out['next'] = 'look at the rack with snapshot_all: the tube should stand in the hole, cap up'
            return out
        offset = np.asarray(check['insertion'].get('offset_at_deck_m', [0, 0, 0]), float)
        if np.isfinite(offset).all():
            aim = aim - offset
        if verdict in ('shallow', 'above'):
            deeper += .005
        if check.get('slip_m') is not None:
            # the tube sits elsewhere in the fingers than first measured: carry that into the next round
            pose = robot._fk_pose(robot.q())
            held['top_l'] = held['top_l'] + np.asarray(pose.rotation().as_matrix()).T @ np.asarray(check['slip_m'])
    pose = robot._fk_pose(robot.q())
    out['lift_out'] = robot.move_path([np.asarray(pose.translation()) + clear*up],
                                      tool_rotations=[np.asarray(pose.rotation().as_matrix())],
                                      duration_s=config.get('duration_s', 7.))
    out['status'] = 'not_seated'
    out['next'] = ('still held, just above the hole: look at the check pictures (yellow = where the arm puts the '
                   'cap top, green = where it was found); pick the points again or choose another hole, and run seat again')
    return out


def run(config, phase, output, dry_run=False):
    """Execute one reviewed phase; caller pairs its receipt with MCP snapshot_all."""
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,config['hub_root'])
    if phase=='measure_lying_objects':
        result=measure_lying_objects(config,output);save(output/'report.json',result);return result
    if phase=='semantic_body_measure':
        # Reuse audit: grasp-from-above consumes a measured target, whereas
        # tip-in-cameras owns semantic matching. Compose its public readers
        # here for lying-body endpoint measurements; no actuator commands.
        sys.path.insert(0,str(Path(config['hub_root'])/'api/see/tip-in-cameras'))
        import tip_in_cameras as tic
        from PIL import Image, ImageDraw
        frames=tic.scene(config['cameras'])
        picks={name:tic.point_from_picks(config['arm'],views,frames,scale=1.,on='upright')
               for name,views in config['picks'].items()}
        cap=tic.point_of(config['arm'],'blue cap',picks['cap']['point_m'],frames=frames)
        result=dict(picks=picks,semantic_cap=cap,images=[])
        for camera,frame in frames.items():
            im=Image.fromarray(frame.rgb);draw=ImageDraw.Draw(im)
            for name,views in config['picks'].items():
                u,v=tic.to_sensor(camera,frame,*views[camera],scale=1.,on='upright')
                draw.ellipse((u-5,v-5,u+5,v+5),outline='red',width=2)
                draw.text((u+7,v),name,fill='red')
            if 'pixel' in cap['cameras'][camera]:
                u,v=cap['cameras'][camera]['pixel']
                draw.ellipse((u-8,v-8,u+8,v+8),outline='lime',width=2)
            path=output/f'{camera}.png';im.save(path);result['images'].append(str(path))
        save(output/'report.json',result);return result
    if phase=='measure_depth':
        result=measure_depth_points(config,output);save(output/'report.json',result);return result
    if phase=='endpoint_hypotheses':
        result=endpoint_hypotheses(config,output);save(output/'report.json',result);return result
    if phase=='plane_correspondence':
        result=plane_correspondence(config,output);save(output/'report.json',result);return result
    if phase=='plane_points':
        result={}
        for name,pixel in config['source_points'].items():
            folder=output/name;folder.mkdir()
            result[name]=plane_correspondence({**config,'source_pixel':pixel},folder)
        save(output/'report.json',result);return result
    if phase=='measure':
        result=measure(config['hub_root'],config['arm'],config['points'],output)
        save(output/'report.json',result);return result
    if phase=='free_holes':
        result=free_holes(config,output);save(output/'report.json',result);return result
    if phase=='check_insertion':
        result=check_insertion(config,output);save(output/'report.json',result);return result
    from hub.motion import Arm,SITE_IN_LINK6
    from hub.clearance import jaw_point
    robot=Arm(config['arm'],token=config['token'])
    if phase=='tool_overlay':
        # Reuse audit 2026-12-06: hub.clearance.overlay accepts record_path,
        # but its MCP wrapper defaults to the camera's primary arm record.
        # Select the existing accepted arm-specific record; never fit a transform.
        from hub import clearance, vision
        from PIL import Image
        result=dict(arm=config['arm'],hardware_motion=False,views={})
        for camera in config['cameras']:
            record=vision.calibration_path(camera,arm=config['arm'])
            pixels=clearance.overlay(robot,camera,
                rotations_deg=config.get('rotations_deg',[0,90]),record_path=record)
            path=output/f'{camera}-overlay.png'
            Image.fromarray(pixels).save(path)
            result['views'][camera]=dict(record=str(record),image=str(path))
        save(output/'report.json',result)
        return result
    up=-robot.down_axis();current=robot.state()
    result=dict(phase=phase,before=current,dry_run=dry_run,steps=[],next_review='MCP snapshot_all with this arm and its configured task cameras')
    save(output/'report.json',result)
    try:
        if phase=='geometry':
            # Compatibility reader; ordinary phases now include this geometry.
            result['hardware_motion'] = False
        elif phase=='seat':
            result.update(seat(robot,config,output,up,dry_run))
        elif phase in ('home','park'):
            if not dry_run:
                result['steps'].append(robot.go_home(duration_s=config.get('duration_s',6.)) if phase=='home'
                                       else robot.park(duration_s=config.get('duration_s',4.)))
        elif phase in ('close','grip'):
            ratio = 0. if phase=='close' else config['grip_ratio']
            if not dry_run:
                with robot.pressing() if ratio < robot.gripper() else contextlib.nullcontext():
                    result['steps'].append(dict(grip=robot.grip(ratio,duration_s=config.get('grip_duration_s'))))
            if phase=='close':
                result['next_review']='Review actual closure and existing support. For an already racked tube, assess in-place straightening before deciding on a lift.'
        else:
            q=robot.q();site=np.asarray(robot._fk_pose(q).rotation().as_matrix())
            if phase in ('lift','lift_empty','close_lift'):
                # Reuse native jaw geometry: flange rise is wrong when pointing
                # drifts. Save both before motion, including the full return pose.
                # This is evidence, not an automatic return or support verdict.
                result['before_geometry']=jaw_point(robot)
                result['vertical_m']=up.tolist()
                result['return_pose']=dict(waypoints_m=[current['ee_xyz_m']],
                                           tool_rotations=[site.tolist()])
            selected_plan = None
            if phase=='correct':
                result['goal_m']=config['goal_m']
                points=[np.asarray(config['goal_m'],float)];rotations=[site]
            elif phase=='approach':
                cap=np.asarray(config['cap_m'],float);heading=np.asarray(config['body_direction'],float);heading-=up*np.dot(heading,up);heading/=np.linalg.norm(heading)
                axis=np.asarray(config.get('approach_tool_axis',-up))
                mount=float(robot.profile.get('tool',{}).get('mount_rotation_deg',0.))
                reference=config.get('grasp_reference','mounted_y')
                rotation=rotation_for_grasp(axis,np.cross(heading,up)*config.get('closing_sign',1),
                                            SITE_IN_LINK6,mount,reference)
                result['grasp_reference']=dict(axis=reference,mount_rotation_deg=mount,
                                               additional_roll_deg=config.get('grasp_tool_roll_deg',0.))
                if config.get('grasp_tool_roll_deg'):
                    rotation=Rotation.from_rotvec(axis/np.linalg.norm(axis)*np.deg2rad(config['grasp_tool_roll_deg'])).as_matrix()@rotation
                rotation=Rotation.from_rotvec(up*np.deg2rad(config.get('grasp_yaw_deg',0.))).as_matrix()@rotation
                jaw=cap+float(config.get('cap_inset_m',0))*heading
                def approach_path(rotation):
                    link6=rotation@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T
                    flange=jaw-link6@np.asarray(robot.profile['tool']['jaw_point_link6_m'])
                    hover=float(config['hover_m'])
                    points=[flange+hover*up,flange] if hover else [flange]
                    rotations=[rotation]*len(points)
                    if config.get('start_lift_m'):
                        points.insert(0, robot.ee()+float(config['start_lift_m'])*up)
                        rotations.insert(0, site)
                    return points,rotations
                points,rotations=approach_path(rotation)
                # Preserve an explicitly selected visual alignment by default.
                # A half-turn has the same endpoint finger line, but a different sweep.
                half_turn_default = False if any(k in config for k in
                    ('grasp_tool_roll_deg', 'grasp_yaw_deg')) else 'auto'
                if config.get('grasp_half_turn',half_turn_default)=='auto' and not config.get('tool_axes'):
                    # The gripper is empty here and its two fingers are alike: the same grasp half a turn
                    # round is the same grasp. Plan both and take the one the arm reaches with less travel.
                    # 2026-12-02: arm1's wrist stops at +1.34 rad (the planner's model said +3), so a grasp
                    # needing more stalled half-turned; the other way round was in reach.
                    turned=Rotation.from_rotvec(axis/np.linalg.norm(axis)*np.pi).as_matrix()@rotation
                    other=approach_path(turned)
                    plans=[robot.plan_path(p,tool_rotations=r) for p,r in ((points,rotations),other)]
                    costs=[_plan_cost(p) for p in plans]
                    result['half_turn']=dict(asked=costs[0],turned=costs[1],chosen='turned' if costs[1]<costs[0] else 'asked',
                                             note='(not reached, joint travel + degrees off / 10); grasp_half_turn: false keeps the asked roll')
                    if costs[1]<costs[0]:
                        points,rotations=other
                    selected_plan=plans[1 if costs[1]<costs[0] else 0]
            elif phase=='close_lift':
                points=[robot.ee()+float(config['lift_m'])*up];rotations=[site]
            elif phase=='right':
                turn=(Rotation.from_rotvec(up*np.deg2rad(config['yaw_only_deg'])).as_matrix()
                      if 'yaw_only_deg' in config else
                      upright_turn(config['body_direction'],up,config.get('upright_yaw_deg',0.)))
                if config.get('body_tilt_deg'):
                    toward=np.asarray(config['body_tilt_toward'],float)
                    toward=toward-up*np.dot(toward,up);toward/=np.linalg.norm(toward)
                    angle=np.deg2rad(config['body_tilt_deg'])
                    target=-up*np.cos(angle)+toward*np.sin(angle)
                    turn=upright_turn(target,up).T@turn
                rotation=turn@site
                jaw=np.asarray(jaw_point(robot)['jaw_point_m'])
                destination=np.asarray(config.get('jaw_m',jaw))
                tip_target=config.get('tip_target_m')
                if 'insertion_hole_m' in config:
                    tip_target=tip_at_insertion(config['insertion_hole_m'],up,
                        turn@np.asarray(config['body_direction']),config['insertion_depth_m'])
                if tip_target is not None:
                    cap=np.asarray(config['observed_cap_m'])
                    tip=np.asarray(config['observed_tip_m'])
                    destination=np.asarray(tip_target)-turn@(tip-jaw)
                link6=rotation@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T
                points=[destination-link6@np.asarray(robot.profile['tool']['jaw_point_link6_m'])];rotations=[rotation]
                if config.get('relief_m'):
                    points.insert(0,robot.ee()+config['relief_m']*up);rotations.insert(0,site)
            elif phase=='move':
                points=np.asarray(config['waypoints_m']);rotations=config.get('tool_rotations',[site]*len(points))
            elif phase=='place_tip':
                points,placement=placement_path(robot,config,output,up)
                result.update(placement)
                rotations=[site]*len(points)
            elif phase in ('lift','lift_empty'):
                points=[robot.ee()+float(config['lift_m'])*up];rotations=[config.get('lift_rotation',site)]
            elif phase=='release':
                points=[robot.ee()+float(config['retreat_m'])*up];rotations=[site]
                result['note']='Release after current support review; opening and retreat have separate receipts. A retreat failure does not undo opening.'
            else: raise ValueError(phase)
            path_orientation = ({'tool_axes': config['tool_axes']} if config.get('tool_axes') and phase!='correct'
                                else {'tool_rotations': rotations})
            # The alternatives were planned from this same measured state. Reuse
            # that receipt; move_path still owns fresh native execution planning.
            result['plan']=(selected_plan if selected_plan is not None else
                            robot.plan_path(points,**path_orientation))
            save(output/'report.json',result)
            if not dry_run:
                grip_options = {'duration_s':config.get('grip_duration_s')}
                # Reopen and correct a reviewed empty grasp in the same phase.
                # The public gripper and Cartesian adapters remain the only actuators.
                if 'grip_before_ratio' in config:
                    ratio = config['grip_before_ratio']
                    with robot.pressing() if ratio < robot.gripper() else contextlib.nullcontext():
                        result['steps'].append(dict(grip=robot.grip(ratio,**grip_options)))
                if phase=='approach':result['steps'].append(dict(grip=robot.grip(config['open_ratio'],**grip_options)))
                if phase=='close_lift':result['steps'].append(dict(grip=robot.grip(0.,expect='object',**grip_options)))
                if phase=='release':result['steps'].append(dict(grip=robot.grip(config['open_ratio'],**grip_options)))
                save(output/'report.json',result)
                context = robot.attached_payload() if config.get('verified_payload') and phase in ('right','move','correct','place_tip','lift') else contextlib.nullcontext()
                with context as monitor:
                    with robot.pressing() if config.get('intentional_pressing', False) else contextlib.nullcontext():
                        result['steps'].append(robot.move_path(points,**path_orientation,duration_s=config.get('duration_s',7.)))
                if monitor is not None: result['attachment']=monitor.report()
                if phase in ('lift','close_lift') and config.get('hold_s') is not None:
                    # A dwell preserves the existing grip command. Reclosing
                    # here was an unnecessary actuator action, not a readback.
                    result['hold_before']=robot.state()
                    started=time.monotonic()
                    time.sleep(float(config['hold_s']))
                    result['hold_elapsed_s']=time.monotonic()-started
                    result['hold_after']=robot.state()
    except Exception as exc:
        import traceback
        result['traceback']=traceback.format_exc()
        result['error']=str(exc);result['motion_report']=getattr(exc,'motion_report',None)
    finally:
        try:
            result['after']=robot.state();result['geometry']=jaw_point(robot)
        except Exception as exc:
            result['state_read_error']=str(exc)
        try:
            # Reuse audit 2026-12-10: use the hub's measured mounted frame,
            # not a guessed finger direction or a separate geometry phase.
            # Reporting only: failure preserves the motion/state receipts.
            from hub.clearance import link6_pose
            mounted, _ = link6_pose(robot)
            result['mounted_rotation_robot'] = np.asarray(mounted).tolist()
            result['closing_axis_robot'] = np.asarray(mounted)[:, 1].tolist()
        except Exception as exc:
            result['mounted_geometry_error'] = str(exc)
        result['execution_summary']=execution_summary(result)
        save(output/'report.json',result)
    return result


def detailed_phase(config, phase, output, dry_run=False):
    """Compose saved RGB detail rendering with the existing reviewed tube phase.

    Reuse audit 2026-12-03: find_api(calls=['show_object_depth.py',
    'right_capped_tube.py']) found no composition. Calls both lower APIs;
    detail_views contains explicit saved observations and display boxes. Details
    are evidence only and never certify landmark identity or authorize motion.
    """
    import contextlib, io
    sys.path.insert(0, str(WORK/'see/rgbd_correspondence'))
    from show_object_depth import render_depth_detail, render_rgb_detail
    output=Path(output); output.mkdir(parents=True,exist_ok=False)
    details=[]
    for index, view in enumerate(config.get('detail_views', [])):
        view=dict(view)
        renderer=render_depth_detail if view.pop('mode', 'rgb') == 'depth' else render_rgb_detail
        log=io.StringIO()
        with contextlib.redirect_stdout(log):
            detail=renderer(**view, output=output/f'detail{index}')
        details.append(detail)
    result=run(config,phase,output/'phase',dry_run)
    combined=dict(details=details,phase_result=result)
    save(output/'report.json',combined)
    return result

def preview_yaws(config, output):
    """Rank yaw hypotheses at the supplied goal through the existing righting planner.

    For rack recovery, first supply the measured insertion target and held cap/tip,
    not just a convenient free-space jaw point. The best endpoint orientation is
    returned first; this preview never moves and does not establish cable clearance.
    Candidate angles are search hypotheses, not recorded poses or motion limits.
    """
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    rows=[]
    for index,yaw in enumerate(config.get('yaw_candidates_deg', [0, -60, 60, -120, 120, 180])):
        trial={**config,'upright_yaw_deg':yaw}
        path=output/f'candidate{index}'
        report=run(trial,'right',path,True)
        save(path/'config.json',trial)
        stage=report['plan']['stages'][-1]
        rows.append(dict(yaw_deg=yaw,valid=report['plan']['valid'],
            rotation_error_deg=stage['rotation_error_deg'],
            position_residual_m=stage['position_residual_m'],q=stage['q'],config=str(path/'config.json')))
    # A valid plan can still miss the requested orientation by several degrees.
    # Rank that error before position residual; do not merely take the first valid yaw.
    rows.sort(key=lambda row: (not row['valid'], row['rotation_error_deg'],
                               row['position_residual_m'], abs(row['yaw_deg'])))
    save(output/'report.json',rows)
    return rows

def preview_approaches(config, output):
    """Compare explicit approach hypotheses through the existing phase planner.

    Reuse audit: plan_grasp searches pointing; this unit's approach also fixes
    the cap-relative closing direction, so reuse run rather than copy IK.
    """
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    rows=[]
    for index, changes in enumerate(config['approach_candidates']):
        trial={**config,**changes};path=output/f'candidate{index}'
        report=run(trial,'approach',path,True);save(path/'config.json',trial)
        rows.append(dict(candidate=index,changes=changes,valid=report.get('plan',{}).get('valid'),
            stages=[{k:s.get(k) for k in ('position_residual_m','rotation_error_deg','q')}
                    for s in report.get('plan',{}).get('stages',[])],config=str(path/'config.json')))
    save(output/'report.json',rows);return rows

def prepare_body_approaches(config, output):
    """Preview side-body approaches from this arm's measured body point.

    Reuse audit 2026-12-06: preview_approaches already owns full-orientation
    candidate planning. This only supplies measured radial geometry and named
    tilt/height hypotheses; no inter-arm transform, motion or added limits.
    """
    sys.path.insert(0,config['hub_root'])
    from hub.motion import Arm
    from hub.calibrate_tip import TableFrame
    arm=Arm(config['arm'],token=config['token']);table=TableFrame(arm)
    up=np.asarray(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
    body=np.asarray(json.loads(Path(config['body_report']).read_text())['point_robot_m'])
    heading=body-np.asarray(table.origin);heading-=up*(heading@up);heading/=np.linalg.norm(heading)
    trial=dict(config,cap_m=(body+up*config.get('body_above_m',0.)).tolist(),
               body_direction=heading.tolist())
    trial['approach_candidates']=[dict(approach_tool_axis=(heading*np.sin(np.radians(a))-up*np.cos(np.radians(a))).tolist())
                                  for a in config['tilts_deg']]
    return preview_approaches(trial,output)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True);p.add_argument('--phase',required=True)
    p.add_argument('--output',required=True);p.add_argument('--dry-run',action='store_true')
    p.add_argument('--verbose',action='store_true',help='Print full state and plan summaries; default prints short outcome lines')
    a=p.parse_args()
    config=json.loads(Path(a.config).read_text())
    if a.phase=='prepare_body_approaches':
        print(json.dumps(prepare_body_approaches(config,a.output),indent=2));sys.exit(0)
    if a.phase=='preview_approaches':
        print(json.dumps(preview_approaches(config,a.output),indent=2));sys.exit(0)
    if a.phase=='preview_yaws':
        print(json.dumps(preview_yaws(config,a.output),indent=2));sys.exit(0)
    r=(detailed_phase(config,a.phase,a.output,a.dry_run) if config.get('detail_views')
       else run(config,a.phase,a.output,a.dry_run))
    if a.phase=='measure': print(json.dumps({k:{f:v.get(f) for f in ('point_robot_m','ray_distance_m','usable_candidate')} for k,v in r.items()},indent=2))
    elif a.phase=='measure_lying_objects':
        print('report='+str(Path(a.output)/'report.json'))
        for camera, view in r.get('views', {config.get('camera'): r}).items():
            print(json.dumps(dict(camera=camera, image=view['image'], marks=[
                {k:mark.get(k) for k in ('number','table_m','length_m','elongation','target_distance_m')}
                for mark in view['marks']])))
    elif not a.verbose:
        print_motion_receipt(r, a.output)
    else:
        print(json.dumps({k:(str(v)[:500] if k in ('error','traceback') else v) for k,v in r.items() if k not in ('plan','steps','measurements','motion_report')},default=lambda x:x.tolist(),indent=2))
        if 'plan' in r:print(json.dumps(dict(valid=r['plan']['valid'],stages=[{k:s.get(k) for k in ('goal_m','position_residual_m','rotation_error_deg','q')} for s in r['plan']['stages']]),indent=2))
