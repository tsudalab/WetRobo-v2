"""One reviewed stage-unload phase, paired with reviewed_phase.js snapshots.

find_api identified routes, fixture entry and the existing carry phases.
Use the latter for side entry, grip, lift, carry, release and park. Mark
before entry. Empty retrace uses routes.back. Loaded exit uses the mark's
horizontal location at lifted height, as back would undo the lift.
All table positions are run inputs in mm. No physical success assumed.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

WORK = Path(__file__).resolve().parents[2]
ROOT = next(p for p in WORK.parents if (p/'hub/motion.py').exists())
sys.path[:0] = list(map(str, [ROOT, ROOT/'api/move/routes', WORK/'carry/right-bottle-from-reviewed-cap',
                             WORK/'grasp/review-grasp-contact/scripts']))
import routes
import right_capped_tube as phases
from contact_review import evaluate_contact_review
from hub import identity, clearance
from hub.calibrate_tip import TableFrame
from hub.motion import Arm, SITE_IN_LINK6


def run(cfg, phase, dest, dry):
    arm = cfg['arm']
    cfg.update(hub_root=str(ROOT), token=identity.load_token(arm), search_nearby=False)
    robot = Arm(arm,token=cfg['token'])
    tf = TableFrame(robot)
    basis = np.array([tf.forward,tf.left,tf.up])
    routes.MARKS = dest.parent/'marks'
    name = cfg.get('mark','entry')
    before = clearance.jaw_point(robot)
    jaw = np.array(before['jaw_point_m'])
    site = robot._fk_pose(robot.q()).rotation().as_matrix()
    extra = {}
    if cfg.get('mark_before') and not dry:
        extra['mark'] = routes.mark(arm,name,robot,by=identity.current_member())
        phases.save(routes.MARKS/(name+'.pose.json'),before)
    if 'review' in cfg:
        review = cfg['review']
        review['image_sha256'] = hashlib.sha256(Path(review['image_path']).read_bytes()).hexdigest()
        extra.update(review=review,decision=evaluate_contact_review(review, now_s=time.time()))
    if phase=='back':
        dest.mkdir(parents=True)
        r = dict(points=len(routes.path_since(arm,name,robot.fk)))
        if not dry:
            r['return'] = routes.back(robot,name,duration_s=cfg['duration_s'])
        phases.save(dest/'report.json',r)
    else:
        if phase=='exit':
            gate = json.loads((routes.MARKS/(name+'.pose.json')).read_text())
            p = tf.table(gate['jaw_point_m'])
            p[2] = tf.table(jaw)[2]
            cfg.update(path_mm=[(p*1000).tolist()], verified_payload=True)
            phase='move'
        if phase=='move':
            if 'delta_mm' in cfg:
                cfg['path_mm']=[tf.table(jaw)*1000+np.asarray(cfg['delta_mm'])]
            pts, rots = [], []
            for row in cfg['path_mm']:
                goal = tf.robot(*(np.array(row[:3])/1000))
                if len(row)>3:
                    yaw,pitch,roll = np.radians(row[3:])
                    forward = np.cos(yaw)*tf.forward+np.sin(yaw)*tf.left
                    axis = np.cos(pitch)*forward-np.sin(pitch)*tf.up
                    closing = np.cross(tf.up,forward)
                    mount = robot.profile['tool']['mount_rotation_deg']
                    rot = Rotation.from_rotvec(roll*axis).as_matrix() @ phases.rotation_for_grasp(
                        axis,closing,SITE_IN_LINK6,mount)
                    flange = goal-axis*robot.profile['tool']['jaw_point_link6_m'][2]
                else:
                    rot = site
                    flange = clearance.grasp_target(robot,goal)['ee_target_m']
                pts.append(np.asarray(flange).tolist())
                rots.append(rot.tolist())
            cfg.update(waypoints_m=pts,tool_rotations=rots)
        r = phases.run(cfg,phase,dest,dry)
    end = clearance.jaw_point(robot)
    info = dict(jaw_mm=tf.table(end['jaw_point_m'])*1000,tip_mm=tf.table(end['jaw_tip_m'])*1000,
                axis=basis@np.array(end['tool_axis']), closing_model=basis@clearance.link6_pose(robot)[0][:,1],
                gap_mm=1000*robot.gripper()*robot.profile['gripper']['max_opening_m'],
                before_mm=tf.table(jaw)*1000,**extra)
    for s in r.get('plan',{}).get('stages',[]):
        q=np.array(s['q'])
        pose=robot._fk_pose(q)
        axis=(pose.rotation().as_matrix()@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T)[:,2]
        print('plan',s['valid'], 'jaw mm',np.round(tf.table(np.array(robot.fk(q))+axis*robot.profile['tool']['jaw_point_link6_m'][2])*1000,1),
              'axis',np.round(basis@axis,3),'rotation err',s.get('rotation_error_deg'),'q',np.round(q,3))
    phases.save(dest/'summary.json',info)
    print(json.dumps(info,default=lambda a:a.round(3).tolist())[:1600])
    print(str(r.get('error',''))[:480], str(r.get('return',''))[:320])
    for s in r.get('steps',[]):
        print({k:s[k] for k in ('status','contacts','grip','reached','worst_joint_error_rad','residual_mm','contact') if k in s}.__str__()[:650])


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('phase','config','output'):
        p.add_argument('--'+k,required=True)
    p.add_argument('--dry-run',action='store_true')
    a=p.parse_args()
    run(json.loads(Path(a.config).read_text()),a.phase,Path(a.output),a.dry_run)
