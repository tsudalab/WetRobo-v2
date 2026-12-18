"""Paired D405 observations, 16 Dec 2026. find_api returned bench-camera-accuracy.
Reuse its poses, hand-eye and touch-height runner. Split stereo_depth.fs_depth into
read_pair and ask to freeze native depth from the SAME broker publication before inference.
"""
import sys, time, json, argparse, shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'wrist-camera-task-compare'))
from survey import Arm, pose, read, dump, np, cv2, BASE, camera, ray, plane, proj, preview
from study import ROOT, at, run
from precision import feedback
from geometry import check_under
sys.path.insert(0,str(ROOT/'api/see/stereo_depth'))
from depth import FRAMES, read_pair, ask, point_xyz
from score import register, rgb

def snapshot(after):
    files=[FRAMES/('d405.'+ext) for ext in ('analysis.jpg','depth.npy','left.png','right.png','json')]
    for _ in range(180):
        time.sleep(.012)
        stamps=[p.stat().st_mtime_ns for p in files]
        if max(stamps)>stamps[-1]: continue
        pair=read_pair('d405')
        if pair['unix_s']<=after: continue
        raw=files[0].read_bytes()
        native=np.load(files[1])
        if stamps==[p.stat().st_mtime_ns for p in files]:
            return pair,raw,native,stamps
    raise RuntimeError('No complete new D405 publication')

def collect(a,d,n=5):
    d.mkdir(parents=True,exist_ok=True)
    dump(d/'pose.json',pose(a))
    for i in range(n):
        p,raw,native,stamps=snapshot(time.time())
        left,right=p.pop('left'),p.pop('right')
        p.update(intr=p['colour_intrinsics'],shape=[*native.shape,3],cw=0,stamp=p['unix_s'],file_stamps_ns=stamps,pose=pose(a))
        t=time.time()
        fs,gpu=ask(left,right,p['fx'],p['baseline_m'])
        p.update(seconds=time.time()-t,gpu_s=gpu)
        (d/f'd405{i}.jpg').write_bytes(raw)
        for k,im in [('left',left),('right',right)]: cv2.imwrite(str(d/f'{k}{i}.png'),im)
        for k,z in [('d405',native),('fs',fs)]: np.save(d/f'{k}{i}.npy',z)
        dump(d/f'd405{i}.json',p)
        print(i,p['stamp'],round(p['seconds'],3),p['pose']['tip'].round(2),flush=True)
    dump(d/'end.json',pose(a))

def watch_contact(stop,d):
    """Keep original wrist and side frames during the descent for review against the joint log."""
    frames={}
    d.mkdir(parents=True)
    while not stop.is_set():
        for cam in ("side","d405"):
            meta=read(FRAMES/(cam+".json"))
            stamp=meta["unix_s"]
            if frames.get(cam)!=stamp:
                fname=d/f"{cam}-{stamp:.6f}.jpg"
                fname.write_bytes((FRAMES/(cam+".analysis.jpg")).read_bytes())
                frames[cam]=stamp
        stop.wait(.12)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('steps',help='JSON step list or file')
    parser.add_argument('--arm',default='arm4')
    parser.add_argument('--dry-run',action='store_true')
    args=parser.parse_args()
    steps=json.loads(args.steps) if args.steps.startswith('[') else read(args.steps)
    a=Arm(args.arm)
    out=args.folder
    out.mkdir(parents=True,exist_ok=True)
    if not (out/'handeye.json').exists(): shutil.copyfile(BASE/'results/handeye.json',out/'handeye.json')
    for s in steps:
        d=out/s['id']
        if args.dry_run:
            print(s)
            if 'tip' in s:
                print(preview(a,[(s['tip'],s.get('axis',[0,0,-1]))],np.array(s.get('look',s['tip'][:2]+[0])),'D'))
            continue
        if 'close' in s or 'feedback' in s:
            d.mkdir()
            dump(d/'request.json',s)
            if 'close' in s: dump(d/'grip.json',a.grip(0))
            if 'feedback' in s: feedback(a,d/'feedback.json',s['tip'],s.get('axis',[0,0,-1]),passes=s.get('passes',3))
            at(a,d,s.get('cams',['d405','side']),1)
            if 'surface_mm' in s: check_under(out,s['id'],s['surface_mm'])
        elif 'tip' in s or 'touch_mm' in s or 'action' in s:
            if "touch_mm" in s:
                import threading
                stop=threading.Event()
                thread=threading.Thread(target=watch_contact,args=(stop,out/(s["id"]+"-frames")))
                thread.start()
                try: run(a,out,[s],False)
                finally: stop.set(); thread.join()
            else: run(a,out,[s],False)
        if 'pairs' in s:
            collect(a,d/'burst',s['pairs'])
if __name__=='__main__': main()
