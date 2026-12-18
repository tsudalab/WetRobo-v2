"""Compose reviewed microtube measurement and existing carry phases (2026-12-10).

Reuse audit: find_api selected tip-in-cameras, top-down-reach, grip-cap-from-above,
and this unit's right_capped_tube phases. All geometry and motion use those APIs.
Inputs are current reviewed upright pixels, never stored replay destinations.
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
import right_capped_tube as carry

def point_payload(robot, config, dry_run=False):
    """Preview and execute the same current-state public pointing path.

    Hindsight 2026-12-10: the old preview ignored flange_m and planned in
    place, although execution translated. No separate pose solver or retry.
    """
    goal = config.get('flange_m', robot.ee().tolist())
    options = {'tool_axes': [config['tool_axis']]}
    if dry_run:
        return robot.plan_path([goal], **options)
    return robot.move_path([goal], duration_s=config.get('duration_s', 6.), **options)

def run(config, phase, output, dry_run=False):
    if phase == 'saved_review':
        output = Path(output); output.mkdir(parents=True, exist_ok=False)
        images = []
        for name, spec in config['saved_images'].items():
            im = Image.open(spec['path']).crop(spec['box'])
            im.resize((768,768)).save(output/(name+'.png'))
            images.append(str(output/(name+'.png')))
        return {'images':images}
    root = Path(config['hub_root'])
    sys.path[:0] = [str(root), str(root/'api/see/tip-in-cameras'),
                    str(root/'api/move/top-down-reach'), str(root/'api/cap/grip-cap-from-above')]
    import tip_in_cameras as tic
    import top_down_reach as reach
    from hub.motion import Arm
    from hub.calibrate_tip import TableFrame
    if phase in ('point_payload','point_candidates'):
        # find_api: reuse Arm.point_tool, whose pointing API retains joint 6.
        robot = Arm(config['arm'], token=config['token'])
        output = Path(output); output.mkdir(parents=True, exist_ok=False)
        if phase == 'point_candidates':
            initial = robot._fk_pose(robot.q()).rotation().as_matrix()
            down = np.asarray(robot.down_axis()); body=np.asarray(config['body_direction']);body/=np.linalg.norm(body)
            result = {'candidates':[]}
            for axis in config['tool_axes']:
                goal=(robot.ee()+np.asarray(config.get('flange_delta_m',[0,0,0]))).tolist()
                plan=robot.plan_path([goal],tool_axes=[axis])
                stage=plan['stages'][-1]
                future=robot._fk_pose(np.asarray(stage['q'])).rotation().as_matrix()
                predicted=future@initial.T@body
                result['candidates'].append({'tool_axis':axis,'flange_m':goal,'valid':plan['valid'],'predicted_body_down_deg':float(np.rad2deg(np.arccos(np.clip(predicted@down,-1,1)))),'predicted_body':predicted.tolist(),'plan':plan})
            carry.save(output/'report.json',result)
            return {'candidates':[{k:v for k,v in row.items() if k!='plan'} for row in result['candidates']]}
        result = point_payload(robot, config, dry_run)
        carry.save(output/'report.json',result)
        return result
    if phase == 'right_from_points':
        robot = Arm(config['arm'], token=config['token'])
        measured = json.loads(Path(config['points_report']).read_text())['points']
        direction = np.asarray(measured['body_tip']['point_m'])-np.asarray(measured['body_top']['point_m'])
        from hub.clearance import jaw_point
        jaw = np.asarray(jaw_point(robot)['jaw_point_m'])
        goal = jaw - np.asarray(robot.down_axis())*config.get('clearance_lift_m',0.)
        return carry.run(dict(config,body_direction=direction.tolist(),jaw_m=goal.tolist()),'right',output,dry_run)
    if phase in ('cap_hover', 'cap_grip', 'cap_close'):
        sys.path.insert(0,str(carry.WORK/'cap/grip-cap-from-above'))
        import grip_cap
        robot = Arm(config['arm'], token=config['token'])
        output = Path(output); output.mkdir(parents=True, exist_ok=False)
        def review(label, arm, receipt):
            carry.save(output/(label+'.json'), receipt)
            print('REVIEW '+label, flush=True)
            input()
        if phase == 'cap_hover':
            result = grip_cap.prepare_camera_hover(robot,config['cap_m'],approach_height_m=config.get('approach_height_m',.06))
        elif phase == 'cap_close':
            result = grip_cap.close_reviewed(robot)
        else:
            result = grip_cap.grip_camera_height(robot,config['cap_m'],config['diameter_mm'],depth_m=config.get('depth_m',.008),review=review)
        carry.save(output/'report.json',result)
        return result
    if phase == 'translate':
        robot = Arm(config['arm'], token=config['token'])
        return carry.run(dict(config, waypoints_m=[(robot.ee()+np.asarray(config['delta_m'])).tolist()]), 'move', output, dry_run)
    if phase not in ('reviewed_points', 'mark'):
        return carry.run(config, phase, output, dry_run)
    output = Path(output); output.mkdir(parents=True, exist_ok=False)
    robot = Arm(config['arm'], token=config['token'])
    if phase == 'mark':
        from hub import routes
        if config.get('marks_dir'):
            routes.MARKS = Path(config['marks_dir'])
        result = routes.mark(robot.name, config['mark_name'], robot, by='labowner-codex')
    else:
        frames = tic.scene(config['cameras'])
        result = {'points': {}, 'images': []}
        tf = TableFrame(robot)
        for name, spec in config['reviewed_points'].items():
            picks = spec['picks']
            if len(picks) == 1:
                camera = next(iter(picks))
                point = tic.point_on_table(robot.name, camera, picks[camera], spec['height_m'], frame=frames[camera], scale=1.)
                point['height_provenance'] = spec['height_provenance']
            else:
                point = tic.point_from_picks(robot.name, picks, frames, scale=1., on='upright')
            if 'point_m' in point:
                point['table_m'] = tf.table(point['point_m']).tolist()
                point['reach'] = reach.where(robot.name, point['point_m'])
                link = reach.arm_to_arm(robot.name, config.get('observer','arm2'))
                point['observer'] = {'through_camera':link['through_camera'],
                    'point_m':(link['transform'] @ np.r_[point['point_m'],1])[:3].tolist() if link['transform'] is not None else None}
            result['points'][name] = point
        for camera, frame in frames.items():
            im = Image.fromarray(frame.rgb).rotate(-tic._rotation(camera), expand=True)
            d = ImageDraw.Draw(im)
            for name, spec in config['reviewed_points'].items():
                if camera in spec['picks']:
                    x,y = np.array(spec['picks'][camera])*im.size
                    d.ellipse((x-5,y-5,x+5,y+5),outline='red',width=2)
                    d.text((x+7,y),name,fill='red')
            path = output/f'{camera}.png'; im.save(path); result['images'].append(str(path))
    carry.save(output/'report.json', result)
    return result

if __name__ == '__main__':
    p=argparse.ArgumentParser(); p.add_argument('--config',required=True); p.add_argument('--phase',required=True)
    p.add_argument('--output',required=True); p.add_argument('--dry-run',action='store_true')
    a=p.parse_args(); r=run(json.loads(Path(a.config).read_text()),a.phase,a.output,a.dry_run)
    print(json.dumps(r if a.phase in ('reviewed_points','mark') else r.get('execution_summary',r),default=lambda v:v.tolist()))
