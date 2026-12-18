"""Audit a reviewed upward escape from shallow payload contact, 2026-10-18.

Does not remove cloud points. Only the explicitly imaged occupied start may
violate the free-space margin: signed separation must improve until it clears.
Tool sweeps and all actuator guards remain mandatory in the caller.
"""
import numpy as np
from scipy.spatial import ConvexHull


def audit_contact_retreat(world,cloud,transform,intrinsics,shape,delta,up,margin,padding,boxes):
    delta=np.asarray(delta);up=np.asarray(up);up=up/np.linalg.norm(up)
    rise=float(delta@up);lateral=float(np.linalg.norm(delta-rise*up))
    cam=(cloud-transform[:3,3])@np.linalg.inv(transform[:3,:3]).T
    fx,fy,cx,cy=intrinsics
    uv=np.c_[fx*cam[:,0]/cam[:,2]+cx,fy*cam[:,1]/cam[:,2]+cy]/(np.array(shape[::-1])-1)
    reviewed=np.zeros(len(cloud),bool)
    for box in boxes:
        b=np.asarray(box,float)
        if b.shape!=(4,) or np.any(b<0) or np.any(b>1) or np.any(b[2:]<=b[:2]):raise ValueError('Normalized contact region required')
        reviewed|=np.all(uv>=b[:2],axis=1)&np.all(uv<=b[2:],axis=1)&(cam[:,2]>0)
    gaps=[]
    for vertices in world:
        hull=ConvexHull(vertices)
        gaps.append(np.max(cloud@hull.equations[:,:3].T+hull.equations[:,3],axis=1))
    gaps=np.asarray(gaps);bad=np.any(gaps<margin,axis=0)
    active=gaps[:,bad]
    occupied=bool(np.any(bad))
    improving=True
    if occupied:
        for col in active.T:
            last=int(np.flatnonzero(col<margin)[-1])
            if col[0]>=margin or np.any(np.diff(col[:min(last+2,len(col))]) < -1e-7):improving=False
    result=dict(rise_m=rise,lateral_m=lateral,initial_signed_gap_m=float(gaps[0].min()),
        final_signed_gap_m=float(gaps[-1].min()),all_violations_in_reviewed_region=bool(np.all(reviewed[bad])),
        improving_signed_separation=improving,required_margin_m=float(margin),
        maximum_initial_overlap_m=float(max(0,-gaps[0].min())),reviewed_points=int(bad.sum()))
    result['accepted']=bool(.02<=rise<=.06 and lateral<1e-6 and occupied and
        np.all(reviewed[bad]) and improving and gaps[0].min()>=-padding and gaps[-1].min()>=margin)
    return result
