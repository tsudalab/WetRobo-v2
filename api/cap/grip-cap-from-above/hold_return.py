"""Run the cap-grip unit with image reviews and a measured same-hole lift/return.

find_api checked grasp-from-above, rack-holes, right-bottle-from-reviewed-cap,
and flask-cycles on 2026-12-08: those use geometric approaches or displaced
payload placement. This runner instead calls the requested grip_cap touch-height
sequence, and returns to its measured grasp pose without selecting a new hole.
It extends grip-cap-from-above through its optional review callback, not a copy
of its contact or grasp logic. No successful physical result is presumed.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / 'hub/motion.py').exists())
sys.path[:0] = [str(ROOT), str(ROOT / 'api/see/tip-in-cameras'), str(ROOT / 'api/move/top-down-reach')]
from hub.motion import Arm
from hub.calibrate_tip import TableFrame
from hub.multiview import snapshot_all
from hub import registry
import grip_cap
import tip_in_cameras as tic
import top_down_reach

def save(path, data):
    path.write_text(json.dumps(data, indent=2, default=lambda x: x.tolist() if hasattr(x, 'tolist') else str(x)))

def main():
    p = argparse.ArgumentParser()
    p.add_argument('phase', choices=['measure', 'grip', 'close', 'finish', 'park', 'retreat'])
    p.add_argument('--arm', required=True)
    p.add_argument('--run', type=Path, required=True)
    p.add_argument('--near-table', nargs=3, type=float)
    p.add_argument('--cameras', nargs='+', required=True)
    p.add_argument('--diameter-mm', type=float, default=34)
    p.add_argument('--lean-deg', type=float)
    p.add_argument('--lift-m', type=float, default=0.03)
    p.add_argument('--hold-s', type=float, default=2)
    p.add_argument('--external-capture', action='store_true', help='Receive hub MCP snapshot receipts when local publication is read-only')
    p.add_argument('--camera-height', action='store_true')
    a = p.parse_args()
    a.run.mkdir(parents=True, exist_ok=True)
    arm = Arm(a.arm)
    tf = TableFrame(arm)
    def snap(label):
        if a.external_capture:
            print('CAPTURE ' + label + ': supply reviewed MCP snapshot report path', flush=True)
            path = input().strip()
            r = json.loads(Path(path).read_text())
            save(a.run / (label + '.json'), r)
            return r
        wrist = [c['name'] for c in registry.devices()['cameras'].values() if c.get('wrist_of') == arm.name]
        r = snapshot_all(arm=arm.name, cameras=list(dict.fromkeys(a.cameras + wrist)), output=a.run / (label + '-' + str(time.time_ns())))
        save(a.run / (label + '.json'), r)
        print(json.dumps({'snapshot': label, 'image': r['snapshot']['image']}), flush=True)
        return r
    def review(label, arm, result):
        save(a.run / (label + '-grip.json'), result)
        snap(label)
        print('REVIEW ' + label + ': enter continue after inspecting images', flush=True)
        if input().strip() != 'continue':
            raise RuntimeError('Review requested correction; current pose retained')
    if a.phase == 'measure':
        frames = tic.scene(a.cameras)
        r = tic.point_of(a.arm, 'blue cap', near_m=tf.robot(*a.near_table), frames=frames)
        if r.get('ok'):
            top = np.asarray(r['point_m'])
            r['table_m'] = tf.table(top).tolist()
            r['reach'] = top_down_reach.where(a.arm, top - tf.up * grip_cap.DEPTH_M)
            r['proposed_lean_deg'] = grip_cap.lean_that_reaches(a.arm, [top + tf.up * (grip_cap.HOVER_M + grip_cap.HEADROOM_M), top - tf.up * grip_cap.DEPTH_M])
        save(a.run / 'measure.json', r)
        import cv2
        for camera, row in r['cameras'].items():
            if 'pixel' in row:
                im = cv2.cvtColor(frames[camera].rgb, cv2.COLOR_RGB2BGR)
                uv = tuple(round(v) for v in row['pixel'])
                cv2.circle(im, uv, 18, (0, 255, 0), 2)
                cv2.putText(im, '50 mL cap', uv, cv2.FONT_HERSHEY_SIMPLEX, .6, (0, 255, 0), 2)
                cv2.imwrite(str(a.run / (camera + '-selection.jpg')), im)
        print(json.dumps(r), flush=True)
        snap('before')
    elif a.phase == 'grip':
        top = json.loads((a.run / 'measure.json').read_text())['point_m']
        if a.camera_height:
            r = grip_cap.grip_camera_height(arm, top, a.diameter_mm, review=review)
        else:
            r = grip_cap.grip(arm, top, a.diameter_mm, lean_deg=a.lean_deg, cameras=False, review=review)
        save(a.run / 'grip.json', r)
        print(json.dumps(r), flush=True)
        snap('gripped')
    elif a.phase == 'close':
        r = grip_cap.close_reviewed(arm)
        save(a.run / 'grip.json', r)
        print(json.dumps(r), flush=True)
        snap('gripped')
    elif a.phase == 'finish':
        start, axis = arm.ee(), arm.tool_axis()
        save(a.run / 'return_pose.json', {'ee': start, 'axis': axis})
        r = {'start': start.tolist()}
        r['lift'] = arm.move_path([(start + tf.up * a.lift_m).tolist()], duration_s=3.0, preserve_rotation=True)
        r['lifted_ee'] = arm.ee().tolist()
        r['rise_mm'] = float((arm.ee() - start) @ tf.up * 1000)
        r['grip_lifted'] = arm.grip(0.0)
        time.sleep(a.hold_s)
        r['hold_s'] = a.hold_s
        save(a.run / 'lift.json', r)
        snap('lifted')
        print(json.dumps(r), flush=True)
        print('REVIEW lifted: enter continue to return', flush=True)
        if input().strip() != 'continue':
            return
        r['return'] = arm.move_path([start.tolist()], duration_s=3.0, preserve_rotation=True)
        save(a.run / 'return.json', r)
        review('returned', arm, r)
        r['release'] = grip_cap.release(arm)
        save(a.run / 'finish.json', r)
        snap('released')
    elif a.phase == 'retreat':
        r = grip_cap._to(arm, arm.ee() + tf.up * 0.04, pointing=arm.tool_axis())
        save(a.run / 'retreat.json', r)
        snap('retreated')
    else:
        r = arm.park()
        save(a.run / 'park.json', {'result': r, 'state': arm.state()})
        snap('after')

if __name__ == '__main__':
    main()
