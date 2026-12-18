"""Closed profile versus wrist-measured rim. Reuses hub.clearance.tool_parts and rack_holes.fit_circle."""
from survey import Path,np,plane,ray,read,dump
from hub.clearance import tool_parts
from study import rack
def measure(depth):
    f=tool_parts(0.)[1]*1000
    z=f[:,2].max()-depth
    tri=f.reshape(-1,3,3)
    a,b=tri.reshape(-1,3),np.roll(tri,1,axis=1).reshape(-1,3)
    i=(a[:,2]<z)&(b[:,2]>=z)
    u=a[i];v=b[i]
    section=u+(v-u)*((z-u[:,2])/(v[:,2]-u[:,2]))[:,None]
    pts=np.vstack([section,f[f[:,2]>=z]])
    return dict(insertion_mm=depth,tip_z_max_mm=f[:,2].max(),xy_span_mm=np.ptp(pts,axis=0)[:2],diameter_mm=2*np.linalg.norm(pts[:,:2],axis=1).max())
def hole(d,pts,z):
    from trial import getcam
    cam=getcam(d,'M')
    xy=np.array([plane(ray(cam,p),z)[:2] for p in pts])
    fit=rack.fit_circle(xy/1000,tol=.0015)
    return dict(diameter_mm=fit['radius']*2000,centre=fit['centre']*1000,rms_mm=fit['rms_m']*1000,marks=pts,source=str(d))
def positioning_fit(task,target):
    """Describe the tool envelope and radial clearance. No motion or pass/fail decision."""
    if task=='circle':
        depth=0.5
        diameter=2*target['radius']
    else:
        depth=target['depth']
        diameter=target.get('hole_diameter_mm')
    profile=measure(depth)
    if diameter is not None:
        profile.update(opening_mm=diameter,radial_margin_mm=(diameter-profile['diameter_mm'])/2)
    return profile
if __name__=='__main__':
    import sys
    m=[measure(k) for k in [0.5,3,5,8,10,13,15,20]]
    for x in m:print(x)
    data=read('rims.json')
    holes=[hole(Path(f),marks,data['z']) for f,marks in data['large'].items()]
    small=[hole(Path(f),marks,data['z']) for f,marks in data['small'].items()]
    for s in [holes,small]:print([(h['diameter_mm'],h['centre'],h['rms_mm']) for h in s])
    dump('fit.json',dict(mesh=m,large=holes,small=small))
