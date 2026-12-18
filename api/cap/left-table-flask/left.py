"""Left-table flask phases, 2026-12-16. find_api: reuse stereo-depth-accuracy
one.look/solve, survey.oriented, review-grasp-contact and two-arm-threaded-cap.
Points and vectors in each arm's measured level frame, mm. No saved pose replay."""
import argparse,sys,time,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parents[1]/'see/stereo-depth-accuracy'),str(HERE.parent/'two-arm-threaded-cap/scripts')]
import one
from paired import Arm,at,read,dump,np,cv2,pose,collect
from survey import camera,ray,plane,proj,norm,oriented,closing,predicted,tic,BASE
from trial import getcam
from study import Rotation,basis
from module_grasp import score_anchor
from evaluate import measure,map_pixel
from hub.gripper_motion import ramp_and_settle
from hub.motion import grasp_verdict

def measure_views(root,v):
    if 'square' in v:
        src,up,goal,ratio=v['square']
        p=read(root/src/'actual.json');r=read(root/src/'fs/rim.json')
        u=norm(up);a=norm(r['outward']);b=np.cross(a,u)
        R=Rotation.from_rotvec(norm(b)*np.arccos(a@u)*ratio).as_matrix()
        out=[goal+R@np.subtract(p['tip'],r['top']),R@p['axis'],R@p['jaw']]
        print(json.dumps([np.round(x,4).tolist() for x in out]))
        dump(root/src/'correction.json',dict(goal=goal,ratio=ratio,up=up,target=out))
    for name,marks in v.get('wrist',{}).items():
        cams=[getcam(root/k,'D') for k in marks]
        point=tic.meet([ray(c,p) for c,p in zip(cams,marks.values())])[0]
        print(name,point.round(2),'reprojection',[(proj(c,point)-p).round(1).tolist() for c,p in zip(cams,marks.values())])
        if 'output' in v:dump(root/v['output']/(name+'.json'),dict(marks=marks,point=point))
    if 'fs' in v:
        d=root/v['fs']; C=getcam(d,'D');m=read(d/'d4050.json')
        for uv in v['fsmarks']:
            xyz,cov=measure(m,np.load(d/'depth.npy'),map_pixel(m,uv),True)
            print(uv, None if xyz is None else (C[0][:3,:3]@xyz+C[0][:3,3]).round(2),round(cov,2))
    if 'session' in v:
        C=getcam(root/v['session'],'D')
        for xyz in v.get('xyz',[]):print(xyz,proj(C,xyz).round(1))
    for f in v['views']:
        d=root/f
        cs=[camera(d,k) for k in ('side','orbbec')]
        print(f)
        for k,uv in v.get('marks',{}).items():
            r=ray(cs[0],uv[:2])
            x=plane(r,uv[2]) if len(uv)==3 else tic.meet([r,ray(cs[1],uv[2:])])[0]
            print(k,x.round(2),'other',proj(cs[1],x).round(1))
        for x in v.get('xyz',[]):print(x,*[proj(c,x).round(1) for c in cs])
    if len(v['views'])==2:
        for k in ('side','orbbec'):
            a,b=[camera(root/f,k)[0] for f in v['views']]
            X=b@np.linalg.inv(a)
            print(k,'first to second',X.round(3))
            for x in v.get('xyz',[]):print(x,'->',(X@np.r_[x,1])[:3].round(1))

def status(a):
    p=pose(a);p.update(jaw=closing(a,p['T']),q=a.q(),torque=a.torque())
    print(a.name,*[k+'='+str(np.round(p[k],3)) for k in ('tip','axis','jaw','grip','q')],flush=True)
    return p

def route(a,points,d,seconds,dry):
    goals=[];rots=[]
    for pt,ax,j in points:
        g,k=oriented(a,pt,ax,j)
        goals+=g;rots+=k['tool_rotations']
    if dry:
        plan=a.plan_path(goals,tool_rotations=rots)
        print('path',plan['valid'])
        for s in plan['stages']:
            if 'q' not in s:print(str(s)[:170]);continue
            T=predicted(a,s['q'])
            print('tip',(T[:3,3]+T[:3,2]*1000*a.profile['tool']['jaw_tip_link6_m'][2]).round(1),'q',np.round(s['q'],2),'axis',T[:3,2].round(2),'jaw',closing(a,T).round(2))
        return
    result=a.move_path(goals,tool_rotations=rots,duration_s=seconds)
    dump(d/'path.json',result);print(result.get('status'),str(result.get('contacts'))[:140],flush=True)

def ramp(a,ratio,seconds=1):
    r=ramp_and_settle(a.gripper(),ratio,seconds,.55,lambda x:a.grip(x,settle_s=0.),lambda _:a.gripper())
    r.update(grasp_verdict(a,r['measured'],ratio))
    print('width',r['jaw_width_mm'],flush=True)
    return r

def review(root,details):
    import hashlib
    folder,cam,left,right=details
    file=root/folder/(cam+'0.png')
    ev=dict(image_path=str(file),image_sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
            frame_s=read(file.with_suffix('.json'))['stamp'],target_in_gap=True,opposing_sides=True,
            target_moved=False,bounded_trial_justified=True,depth_limitations='Projected pad overlap only. Verify using gap and side view.',
            fingers={key:dict(placement='beside_target',evidence=value) for key,value in zip(('left','right'),(left,right))})
    return dict(review=ev,assessment=one.flask.evaluate_contact_review(ev,now_s=time.time()))

def run(root,name,arm,v,dry):
    d=root/name
    if 'views' in v:return measure_views(root,v)
    a=Arm(arm)
    if 'correct' in v:v['path']=[read(root/k/'correction.json')['target'] for k in v['correct']]
    p=status(a)
    if not dry:
        d.mkdir(parents=True)
        dump(d/'before.json',p);dump(d/'intent.json',v)
    if 'options' in v:
        for row in v['options']:
            goals=[];rots=[]
            for pt,ax,j in row:
                g,k=oriented(a,pt,ax,j)
                goals+=g;rots+=k['tool_rotations']
            pl=a.plan_path(goals,tool_rotations=rots)
            q=np.array([item['q'] for item in pl['stages']])
            T=predicted(a,q[-1]);tip=T[:3,3]+T[:3,2]*1000*a.profile['tool']['jaw_tip_link6_m'][2]
            print('ok' if pl['valid'] else 'no',row[-1][0],np.round(row[-1][1],2),tip.round(),q[-1].round(2),'step',round(float(abs(np.diff(q,axis=0,prepend=[p['q']])).max()),2))
        return
    if 'pick' in v:
        src=root/v['pick']
        if v.get('marks'):one.solve(src,v['marks'])
        res=read(src/'solution.json')
        if 'adjust' in v:res['goal']=np.add(res['goal'],v['adjust'])
        one.approach(a,d,res,dry)
    if 'open' in v and not dry:dump(d/'opening.json',a.grip(v['open']))
    if 'path' in v:route(a,v['path'],d,v.get('s',5),dry)
    if 'review' in v and not dry:dump(d/'review.json',review(root,v['review']))
    if 'close' in v and not dry:dump(d/'close.json',ramp(a,v['close']))
    if dry:return
    time.sleep(.75)
    dump(d/'actual.json',status(a))
    at(a,d,v.get('cams',['side','orbbec','d405']),1)
    if 'look' in v:one.look(a,d/'fs',v['look'])
    dump(d/'done.json',dict(elapsed=time.time()-p['time']))

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('root',type=Path);ap.add_argument('name');ap.add_argument('arm')
    ap.add_argument('args',type=json.loads);ap.add_argument('--dry-run',action='store_true')
    args=ap.parse_args();run(args.root,args.name,args.arm,args.args,args.dry_run)
