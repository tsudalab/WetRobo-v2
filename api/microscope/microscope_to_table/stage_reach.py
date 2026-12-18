"""Measure visible stage landmarks and shared landing options from a snapshot.

find_api located top-down-reach, camera-near-flask-preflight and routes.
Use the registered per-arm transform with tip-in-cameras, hub depth and
top_down_reach.where on one frozen observation. No stereo or motion.
Surface samples only, unvalidated for transparent-body centres.
"""
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image, ImageDraw

WORK = Path(__file__).resolve().parents[2]
ROOT = next(p for p in WORK.parents if (p/'hub/motion.py').exists())
sys.path[:0] = list(map(str, [ROOT, ROOT/'api/see/tip-in-cameras', WORK/'move/top-down-reach']))
import tip_in_cameras as tic
import top_down_reach as reach
from hub import vision


def projected_gap(frame, size, measured, ends, width_mm):
    """Compare seen fingertip separation with rotation hypotheses, leaving head fixed."""
    from scipy.spatial.transform import Rotation
    T = tic.transform(frame.camera,measured['after']['arm'])
    centre = np.array(measured['geometry']['jaw_tip_m'])
    mounted = np.array(measured['mounted_rotation_robot'])
    def project(p):
        return np.asarray(tic.to_upright(frame.camera,frame,*tic.project(T,frame,p),scale=1))*size
    trials = []
    for angle in range(-90,90):
        offset = mounted @ Rotation.from_euler('z',angle,degrees=True).as_matrix()[:,1]*width_mm/2000
        pixels = np.array([project(centre-offset),project(centre+offset)])
        sep = np.diff(pixels,axis=0)[0]
        seen = np.subtract(*ends)
        error = min(np.linalg.norm(sep-seen),np.linalg.norm(sep+seen))
        trials.append((error,angle,pixels.round(1).tolist()))
    return sorted(trials)


def survey(observation, config, output):
    meta = json.loads((observation/'report.json').read_text())
    data = np.load(observation/'frame.npz')
    rgb, depth = data['rgb'], data['depth']
    h,w = rgb.shape[:2]
    cam = meta['camera']
    f = vision.Frame(cam,rgb,depth,*data['intrinsics'],w/depth.shape[1],h/depth.shape[0],meta['frame_s'])
    photo = Image.fromarray(rgb).rotate(-meta['rotation_cw_deg'],expand=True)
    draw = ImageDraw.Draw(photo)
    report = dict(observation=str(observation), time=f.unix_s, points={})
    for phase, ends, width in config.get('gap_reviews',[]):
        measured = json.loads((output.parent/phase/'report.json').read_text())
        trials = projected_gap(f,photo.size,measured,ends,width)
        print(phase, trials[0], [t for t in trials if t[1]%15==0][:4])
        report[phase] = trials
    for name, (x,y,*height) in config['picks'].items():
        pixel = np.array([x,y])/photo.size
        uv = tic.to_sensor(cam,f,*pixel,scale=1,on='upright')
        row = report['points'][name] = dict(pixel=[x,y], raw=uv)
        obs = [vision.point_at(f,*uv,window=i) for i in (0,1,2)]
        row['depth'] = obs
        print(name, 'depth', [p['point_m'] and p['point_m'][2] for p in obs])
        for arm in config['arms']:
            fr = reach.frame(arm)
            up,forward = fr['up'],fr['forward']
            basis = np.array([forward, np.cross(up,forward), up])
            origin,ray = tic.ray(tic.transform(cam,arm),f,uv)
            xyz = vision.to_robot(cam,np.array([o['point_m'] for o in obs if o['point_m']]),arm=arm)
            if height:
                xyz = np.array([origin + ray*((fr['table_up_m']+z-up@origin)/(up@ray)) for z in height])
            readings = []
            for p in xyz:
                t = basis@(p-fr['axis_on_table_m'])
                readings.append(dict(robot_m=p.tolist(),table_m=t.tolist(),reach=reach.where(arm,p)))
            row[arm] = readings
            print(arm, [(np.round(np.array(a['table_m'])*1000).astype(int).tolist(),a['reach']['inside']) for a in readings])
        draw.ellipse((x-4,y-4,x+4,y+4),outline='yellow',width=2)
        draw.text((x+4,y-12),name,fill='yellow',stroke_width=1,stroke_fill='black')
    output.mkdir(parents=True,exist_ok=True)
    photo.save(output/'review.png')
    (output/'survey.json').write_text(json.dumps(report,indent=2))


if __name__ == '__main__':
    obs, picks, dest = map(Path,sys.argv[1:])
    survey(obs,json.loads(picks.read_text()),dest)
