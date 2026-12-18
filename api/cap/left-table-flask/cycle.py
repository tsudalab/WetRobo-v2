"""Reviewed left-table strokes on empty hardware, Dec 16. find_api found
two-arm-threaded-cap/inclined_stroke, turn-in-place and cap_rotation_ledger.
Use their axial geometry, sampled views and review ledger, keeping a low brace.
All targets come from a current observation or an explicit same-grasp reference.
"""
from left import Arm,Path,pose,read,dump,cv2,np,at,Rotation,time,argparse,json,status,ramp,route,norm,sys
import inclined_stroke as st
from concurrent.futures import ThreadPoolExecutor
from threading import Event

def axis_table(a,out):
    f=st.TableFrame(a)
    return np.array([f.forward,f.left,f.up])@np.asarray(pose(a)['B']).T@norm(out)

def evidence(d,record,config):
    frames=record['frames']
    for k,(x,y,w,h) in config['rois'].items():
        seq=[r for r in frames if r['camera']==k]
        if not seq:continue
        selected=[seq[i] for i in np.linspace(0,len(seq)-1,7).astype(int)]
        strip=np.hstack([cv2.imread(str(d/r['file']))[y:y+h,x:x+w] for r in selected])
        cv2.imwrite(str(d/(k+'strip.jpg')),strip)

def inspect(root,name,note,rel=None):
    d=root/name;r=read(d/'step.json')
    if 'op' in r and rel is not None:
        st.ledger.credit_stroke(d.parent/(r['op']+'.json'),d.name+'#0',rel)
    dump(d/'review.json',dict(note=note,relative=rel,time=time.time()))

def crown_path(p,top,up,deg,feed,bias=(0,0,0)):
    """Rotate the actual pads about the measured crown, including an eccentric grasp."""
    model=dict(tool_axis=-np.asarray(up),ee_m=np.asarray(top)/1000)
    pts,rots=st.rising_path(model,np.eye(3),up,deg,feed)
    u=np.subtract(p['tip'],top)
    return [[1000*np.asarray(pt)+R@u+np.array(bias)*f,R@p['axis'],R@p['jaw']]
            for pt,R,f in zip(pts,np.asarray(rots),np.linspace(.25,1,4))]

def pivot(a,top,up,v,d,dry):
    p=status(a)
    goals=crown_path(p,top,up,v['deg'],v.get('feed',0),v.get('bias',[0,0,0]))
    route(a,goals,d,v.get('s',3.4),dry)
    if dry:return
    q=pose(a)
    diff=Rotation.from_matrix(q['T'][:3,:3]@p['T'][:3,:3].T)
    return dict(achieved_deg=np.rad2deg(diff.as_rotvec()@(-up)),rise_mm=(q['tip']-p['tip'])@up,
                status=read(d/'path.json')['status'],pivot=top)

def step(root,name,v,dry=False):
    if 'review' in v and not dry:inspect(root,*v['review'])
    if not name:return
    a=Arm('arm4');b=Arm('arm3')
    cfg=read(root/'setup.json');d=root/name
    up=norm(v.get('out',cfg['out']))
    ax=axis_table(a,up)
    before=pose(a);start=time.time()
    row=dict(v,before=before,body=pose(b),out=up,start=start)
    if not dry:
        d.mkdir(parents=True,exist_ok=False)
        dump(d/'intent.json',row)
    if 'release_body' in v and not dry:dump(d/'release.json',b.grip(v['release_body']))
    if 'brace' in v and not dry:dump(d/'brace.json',ramp(b,v['brace']))
    if 'rewind' in v:
        if not dry:dump(d/'open.json',a.grip(v.get('gap',cfg['gap']),settle_s=.65))
        if 'center' in v:
            # Correct sideways drift on the open rewind, without lifting.
            from left import closing
            p=pose(a); target=np.asarray(v['center'],float)
            axis=norm(v.get('axis',-up))
            line0=closing(a,p['T'])
            goals=[]
            for f in (.33,.67,1.):
                line=Rotation.from_rotvec(axis*np.deg2rad(v['rewind']*f)).apply(line0)
                goals.append([p['tip']+(target-p['tip'])*f,axis,line])
            route(a,goals,d,v.get('rewind_s',3),dry)
            if dry:return
            post=pose(a)
            delta=Rotation.from_matrix(post['T'][:3,:3]@p['T'][:3,:3].T)
            r=dict(achieved_deg=np.degrees(delta.as_rotvec()@axis),rise_mm=(post['tip']-p['tip'])@up)
        else:r=st.rising_turn(a,v['rewind'],0,v.get('rewind_s',3),dry,ax)
        if not dry:
            dump(d/'rewind.json',r)
            at(a,d/'regrip',['d405','orbbec'],1)
            print('rewind',round(r['achieved_deg'],1),'h',round(r['rise_mm'],1))
            if v.get('reclose',True):dump(d/'grip.json',ramp(a,v.get('grip',cfg['grip'])))
    if 'grip' in v and 'rewind' not in v and not dry:dump(d/'grip.json',ramp(a,v['grip']))
    if 'deg' in v:
        args=(a,v['deg'],v.get('feed',0),v.get('s',3.4),dry,ax)
        def turn():
            if 'pivot' in v:
                return pivot(a,read(root/v['pivot']/'fs/rim.json')['top'],up,v,d,dry)
            return st.rising_turn(*args)
        if dry:
            p=turn()
            if p:print(p['valid'],[round(z['q'][-1],2) for z in p['stages']])
            return
        begun,end=Event(),Event()
        with ThreadPoolExecutor(1) as pool:
            job=pool.submit(st.stroke_views,d,cfg['cams'],begun,end)
            begun.set()
            try:
                time.sleep(.4);r=turn()
                dump(d/'stroke.json',r);time.sleep(.45)
            finally:end.set()
            records=job.result();dump(d/'frames.json',records)
        row.update(angle=r['achieved_deg'],rise=r['rise_mm'])
        st.ledger.record_turn(d.parent/(v['op']+'.json'),run=d.name,arm=a.name,requested_deg=v['deg'],achieved_deg=row['angle'],opening_direction=-1,operation=v['op'])
        print('stroke',round(row['angle'],1),'axial mm',round(row['rise'],2),r['status'],records['errors'])
        evidence(d,records,cfg)
    if 'shift' in v:
        ref=pose(a) if 'ref' not in v else read(root/v['ref']/'pose.json')
        point=np.asarray(ref['tip'])+up*v['shift']+np.array(v.get('adjust',[0,0,0]))
        from left import closing
        route(a,[[point,v.get('axis',ref['axis']),v.get('jaw',closing(a,np.array(ref['T'])))]],d,v.get('s',3),dry)
    if dry:return
    time.sleep(.45)
    row.update(end=time.time(),after=status(a),body_end=pose(b))
    dump(d/'step.json',row)
    at(a,d,list(cfg['cams']),1)
    print('seconds',round(row['end']-start,1),'brace',round(row['body_end']['grip']*1000*b.profile['gripper']['max_opening_m'],1))
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('root',type=Path);p.add_argument('name');p.add_argument('config',type=json.loads);p.add_argument('--dry-run',action='store_true')
    args=p.parse_args();step(args.root,args.name,args.config,args.dry_run)
