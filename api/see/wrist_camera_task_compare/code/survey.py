"""Plan and preview wrist views from first-hover surveys. Reuses bench-camera-accuracy geometry and hub path IK."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parent/'bench-camera-accuracy'
sys.path.insert(0,str(BASE/'scripts'))
from study import Arm, basis, pose, np, Rotation, SITE_IN_LINK6, read, dump, tic, cv2
from geometry import camera, ray, plane, proj
FITS={'M':'module.json','D':'handeye.json'}
CAMS={'M':'module2','D':'d405'}
def survey(folder,picks):
    cams=[camera(folder,c) for c in ('side','orbbec')]
    result={}
    for k,(s,o,*z) in picks.items():
        r=ray(cams[0],s)
        if o:
            x,g=tic.meet([r,ray(cams[1],o)])
        else: x,g=plane(r,z[0]),None
        print(k,x.round(1),'gap',None if g is None else round(g,1))
        result[k]=x
    return result
def norm(v):
    return np.asarray(v)/np.linalg.norm(v)
def path(a,points):
    B,h=basis(a.name)
    length=a.profile['tool']['jaw_tip_link6_m'][2]
    axes=[B.T@norm(ax) for xyz,ax in points]
    goals=[B.T@(np.asarray(xyz)/1000+[0,0,h])-ax*length for (xyz,_),ax in zip(points,axes)]
    return goals,dict(tool_axes=axes)
def predicted(a,q):
    B,h=basis(a.name)
    fk=a._fk_pose(q)
    T=np.eye(4)
    T[:3,:3]=B@fk.rotation().as_matrix()@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T
    T[:3,3]=1000*(B@fk.translation()-[0,0,h])
    return T
def closing(a,T):
    return T[:3,:3]@Rotation.from_euler('z',a.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()[:,1]
def preview(a,points,ref,cam):
    goals,kw=path(a,points)
    plan=a.plan_path(goals,**kw)
    last=plan['stages'][-1]
    if not plan['valid']: return {'invalid':str(last)[:160]}
    T=predicted(a,last['q'])
    tip=T[:3,3]+T[:3,2]*a.profile['tool']['jaw_tip_link6_m'][2]*1000
    fit=read(BASE/'results'/FITS[cam])
    C=T@fit['T']
    from types import SimpleNamespace
    uv=proj((C,SimpleNamespace(**fit['intr']),0,0,0),ref)
    return dict(tip=tip.round(1).tolist(),axis=T[:3,2].round(3).tolist(),closing=closing(a,T).round(2).tolist(),uv=uv.round(1).tolist(),range=round(np.linalg.norm(C[:3,3]-ref)),q6=round(last['q'][-1],2))
if __name__=='__main__':
    import json
    if sys.argv[1]=='fixed':
        dump(Path(sys.argv[2]),survey(Path(sys.argv[3]),read(sys.argv[4])))
    if sys.argv[1]=='plan':
        a=Arm('arm4')
        x=np.array(json.loads(sys.argv[2]))
        for p in json.loads(sys.argv[3]):
            print(p,*[preview(a,[p],x,cam) for cam in sys.argv[4]])
    if sys.argv[1]=='point':
        d=Path(sys.argv[2]); cam=sys.argv[3]; C=camera(d,CAMS[cam],X=read(BASE/'results'/FITS[cam]))
        for p in json.loads(sys.argv[4]):print(p,plane(ray(C,p[:2]),p[2]).round(2))

def oriented(a,point,axis,jaw):
    """Transform the desired finger line into the full site rotation for Arm.plan_path/move_path."""
    z=norm(axis)
    x=norm(np.cross(jaw,z))
    y=np.cross(z,x)
    mounted=np.column_stack((x,y,z))
    mount=Rotation.from_euler('z',a.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
    link=mounted@mount.T
    site=basis(a.name)[0].T@link@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix()
    return path(a,[(point,z)])[0],dict(tool_rotations=[site])
def preview_jaw(a,point,axis,jaw):
    goals,kw=oriented(a,point,axis,jaw)
    p=a.plan_path(goals,**kw)
    last=p['stages'][-1]
    t=predicted(a,last['q'])
    tip=t[:3,3]+t[:3,2]*1000*a.profile['tool']['jaw_tip_link6_m'][2]
    return dict(valid=p['valid'],tip=tip.round(2),axis=t[:3,2].round(3),jaw=closing(a,t).round(2),q6=round(last['q'][-1],3))
if __name__=='__main__' and sys.argv[1]=='jaw':
    a=Arm('arm4')
    for p in json.loads(sys.argv[2]):
        for sign in (1,-1): print(preview_jaw(a,*p[:2],sign*np.array(p[2])))
