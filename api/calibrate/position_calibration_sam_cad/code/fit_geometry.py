"""Read-only SAM/depth to measured-pose exact CAD camera calibration candidate.

First checked 2026-10-16. Fits selected arm surfaces, holds the tool out, and
reports every region in an independent saved pose. No motion or registration.
Depth boundary erosion, robust ICP and surface sampling are explicit numerical
choices, not measured accuracy. Inspect overlays and validation before use.
"""
import argparse
import json
from pathlib import Path
import sys
import cv2
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation


def surface(tri,count,rng):
    areas=np.linalg.norm(np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]),axis=1)
    chosen=tri[rng.choice(len(tri),size=count,p=areas/areas.sum())]
    uv=rng.random((count,2)); flipped=uv.sum(axis=1)>1;uv[flipped]=1-uv[flipped]
    return chosen[:,0]+uv[:,0,None]*(chosen[:,1]-chosen[:,0])+uv[:,1,None]*(chosen[:,2]-chosen[:,0])


def prepare(folder,arm):
    import mujoco
    from hub import clearance
    from scipy.spatial.transform import Rotation
    data=dict(np.load(folder/'capture.npz'))
    report=json.loads((folder/'report.json').read_text())
    specs=json.loads((folder/'segmentation.json').read_text())
    masks=np.load(folder/'masks.npz')
    arm.ik.update_configuration(np.array(report['before']['q_rad']))
    model=arm.ik.model;state=arm.ik.configuration.data
    prefix=report['physical_model_prefix']
    rng=np.random.default_rng(421)
    links={}
    for i in range(6):
        bid=mujoco.mj_name2id(model,mujoco.mjtObj.mjOBJ_BODY,f'{prefix}_link{i}')
        tris=[]
        for g in range(model.ngeom):
            if model.geom_bodyid[g]!=bid or model.geom_type[g]!=mujoco.mjtGeom.mjGEOM_MESH or model.geom_group[g]!=2:
                continue
            mesh=int(model.geom_dataid[g]);start=int(model.mesh_vertadr[mesh]);count=int(model.mesh_vertnum[mesh])
            vertices=model.mesh_vert[start:start+count]@state.geom_xmat[g].reshape(3,3).T+state.geom_xpos[g]
            fs=int(model.mesh_faceadr[mesh]);fc=int(model.mesh_facenum[mesh])
            tris.append(vertices[model.mesh_face[fs:fs+fc]])
        if tris:
            links[i]=surface(np.vstack(tris),12000,rng)
    pose=arm.ik.forward_kinematics()
    rotation=pose.rotation().as_matrix()@Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
    rotation=rotation@Rotation.from_euler('z',report['profile']['tool']['mount_rotation_deg'],degrees=True).as_matrix()
    tri=np.vstack(clearance.tool_parts(report['before']['gripper_ratio'])).reshape(-1,3,3)
    links[6]=surface(tri,20000,rng)@rotation.T+pose.translation()
    fx,fy,cx,cy=data['intrinsics'];sx,sy=data['depth_scale']
    h,w=data['depth'].shape
    groups=[]
    allmask=np.zeros_like(data['rgb'][:,:,0],dtype=bool)
    for s in specs:
        mask=masks[s['name']]
        allmask|=mask
        small=cv2.resize(mask.astype('uint8'),(w,h),interpolation=cv2.INTER_NEAREST)
        small=cv2.erode(small,np.ones((3,3),np.uint8)).astype(bool)
        depth=data['depth'].astype(float)
        valid=small&np.isfinite(depth)&(depth>.05)&(depth<5)
        yy,xx=np.nonzero(valid)
        z=depth[yy,xx];u=(xx+.5)*sx-.5;v=(yy+.5)*sy-.5
        cloud=np.c_[(u-cx)*z/fx,(v-cy)*z/fy,z]
        # SAM regions may include adjacent motor housings; preserve those exact CAD parts.
        ids={'upper_arm':[1,2,3],'forearm':[3,4,5],'tool':[6],'wrist':[4,5]}[s['name']]
        cad=np.vstack([links[i] for i in ids])
        groups.append(dict(name=s['name'],cloud=cloud,cad=cad,tree=cKDTree(cad),mask=mask))
    return dict(folder=folder,data=data,report=report,groups=groups,links=links,allmask=allmask)


def fit(groups,initial):
    transform=initial.copy();history=[]
    for step in range(100):
        src=[];dst=[]
        for g in groups:
            p=g['cloud']@transform[:3,:3].T+transform[:3,3]
            d,ids=g['tree'].query(p)
            keep=d<min(.20,max(.012,float(np.quantile(d,.85))))
            src.append(g['cloud'][keep]);dst.append(g['cad'][ids[keep]])
        x=np.vstack(src);y=np.vstack(dst)
        xc=x.mean(axis=0);yc=y.mean(axis=0)
        u,_,vt=np.linalg.svd((x-xc).T@(y-yc))
        r=vt.T@np.diag([1,1,np.linalg.det(vt.T@u.T)])@u.T
        t=yc-r@xc
        change=np.linalg.norm(t-transform[:3,3])+Rotation.from_matrix(r@transform[:3,:3].T).magnitude()
        transform[:3,:3]=r;transform[:3,3]=t
        history.append(dict(step=step,pairs=len(x),rms_m=float(np.sqrt(np.mean(np.sum((x@r.T+t-y)**2,axis=1))))))
        if change<1e-6:
            break
    return transform,history


def metrics(capture,transform):
    out={}
    for g in capture['groups']:
        p=g['cloud']@transform[:3,:3].T+transform[:3,3]
        d,_=g['tree'].query(p)
        out[g['name']]=dict(points=len(d),median_m=float(np.median(d)),p90_m=float(np.quantile(d,.9)),
            p95_m=float(np.quantile(d,.95)),within_10mm_fraction=float(np.mean(d<.01)))
    return out


def overlay(capture,transform,path):
    image=Image.fromarray(capture['data']['rgb']);draw=ImageDraw.Draw(image)
    fx,fy,cx,cy=capture['data']['intrinsics']
    for i,pts in capture['links'].items():
        pts=pts[::5]
        cam=(pts-transform[:3,3])@transform[:3,:3]
        cam=cam[cam[:,2]>.05]
        uv=np.c_[cam[:,0]/cam[:,2]*fx+cx,cam[:,1]/cam[:,2]*fy+cy]
        for x,y in uv:
            draw.point((x,y),fill='cyan' if i<6 else 'yellow')
    image.rotate(-capture['report']['rotate_cw_deg'],expand=True).save(path)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--fit',type=Path,required=True)
    p.add_argument('--validate',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    arm=Arm(json.loads((a.fit/'report.json').read_text())['arm'])
    train=prepare(a.fit,arm);val=prepare(a.validate,arm)
    base=train['data']['transform']
    candidate,history=fit([g for g in train['groups'] if g['name']!='tool'],base)
    independent,ihistory=fit([g for g in val['groups'] if g['name']!='tool'],base)
    report=dict(candidate_transform=candidate.tolist(),independent_transform=independent.tolist(),
        original_transform=base.tolist(),fit_capture=str(a.fit),validation_capture=str(a.validate),
        translation_change_m=(candidate[:3,3]-base[:3,3]).tolist(),
        rotation_change_deg=float(np.degrees(Rotation.from_matrix(candidate[:3,:3]@base[:3,:3].T).magnitude())),
        independent_translation_difference_m=float(np.linalg.norm(independent[:3,3]-candidate[:3,3])),
        independent_rotation_difference_deg=float(np.degrees(Rotation.from_matrix(independent[:3,:3]@candidate[:3,:3].T).magnitude())),
        fit_before=metrics(train,base),fit_after=metrics(train,candidate),
        validation_before=metrics(val,base),validation_after=metrics(val,candidate),
        independent_fit=metrics(val,independent),history=history,independent_history=ihistory,
        registered=False,motion_commanded=False)
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    for name,capture in [('fit',train),('validation',val)]:
        overlay(capture,candidate,a.output/f'{name}_overlay.png')
    for name,capture in [('fit',train),('validation',val)]:
        arrays={}
        for g in capture['groups']:
            arrays[g['name']+'_camera']=g['cloud'];arrays[g['name']+'_cad']=g['cad']
        np.savez_compressed(a.output/f'{name}_points.npz',**arrays)
    print(json.dumps({k:v for k,v in report.items() if k not in ['history','independent_history','candidate_transform','independent_transform','original_transform']},indent=2))


if __name__=='__main__':
    main()
