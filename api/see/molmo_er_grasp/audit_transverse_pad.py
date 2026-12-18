"""Offline CAD transverse-pad audit for a saved endpoint candidate, 2026-10-12.

Uses the Hub's actual finger meshes/transforms and runtime tool profile, without
Arm construction, capture or motion. Finds opposing planar inner finger faces
from triangle geometry, not a symmetric guessed jaw x-span. Compares saved local
cap center corners with those CAD x/z faces. The true cap surface/axis and actual
pad contact are unmeasured; center projection is a necessary geometric diagnostic,
not grasp proof or a new control command.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import numpy as np


def inside_triangles(point, triangles, tol=1e-10):
    a=triangles[:,0];v0=triangles[:,1]-a;v1=triangles[:,2]-a;v2=np.asarray(point)-a
    det=v0[:,0]*v1[:,1]-v0[:,1]*v1[:,0]
    usable=abs(det)>1e-14
    u=np.zeros(len(det));v=np.zeros(len(det))
    u[usable]=(v2[usable,0]*v1[usable,1]-v2[usable,1]*v1[usable,0])/det[usable]
    v[usable]=(v0[usable,0]*v2[usable,1]-v0[usable,1]*v2[usable,0])/det[usable]
    return bool(np.any(usable&(u>=-tol)&(v>=-tol)&(u+v<=1+tol)))


def closing_ray_hits(point_xz, triangles):
    """Intersect a y-directed line with actual triangles, including sloped faces."""
    projected=triangles[:,:,[0,2]];a=projected[:,0];v0=projected[:,1]-a;v1=projected[:,2]-a;v2=np.asarray(point_xz)-a
    det=v0[:,0]*v1[:,1]-v0[:,1]*v1[:,0];usable=abs(det)>1e-14
    u=np.zeros(len(det));v=np.zeros(len(det))
    u[usable]=(v2[usable,0]*v1[usable,1]-v2[usable,1]*v1[usable,0])/det[usable]
    v[usable]=(v0[usable,0]*v2[usable,1]-v0[usable,1]*v2[usable,0])/det[usable]
    good=usable&(u>=-1e-10)&(v>=-1e-10)&(u+v<=1+1e-10)
    values=triangles[:,0,1]+u*(triangles[:,1,1]-triangles[:,0,1])+v*(triangles[:,2,1]-triangles[:,0,1])
    return np.unique(np.round(values[good],9))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--run-dir',type=Path,required=True)
    p.add_argument('--probe',type=Path,required=True);p.add_argument('--candidate',type=int,required=True)
    p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    obs=json.loads((args.run_dir/'observation.json').read_text());probe=json.loads(args.probe.read_text())
    candidate=next(x for x in probe['candidates'] if x['index']==args.candidate)
    profile_path=args.hub_root/'arms'/f"{obs['arm']}.json";profile=json.loads(profile_path.read_text())
    offset=np.asarray(profile['tool']['jaw_point_link6_m']);tip=np.asarray(profile['tool']['jaw_tip_link6_m'])
    sys.path.insert(0,str(args.hub_root));from hub import clearance
    _,fingers=clearance.tool_parts(0.)
    count=len(clearance._stl(clearance.ASSETS/'link7.stl'))
    parts=[fingers[:count].reshape(-1,3,3),fingers[count:].reshape(-1,3,3)]
    geo=candidate['nominal_command_geometry'];local=np.asarray(geo['cap_height_envelope_fit']['local_tool_offsets_m'])
    nominal=np.asarray(geo['target_offset_tool_frame_m_each_frame'])
    report={'hardware_actions':False,'capture_actions':False,'candidate_index':args.candidate,
        'candidate_label':candidate['label'],'probe_path':str(args.probe),'probe_sha256':hashlib.sha256(args.probe.read_bytes()).hexdigest(),
        'runtime_profile_sha256':hashlib.sha256(profile_path.read_bytes()).hexdigest(),
        'runtime_tool_matches_saved':profile['tool']==obs['profile']['tool'],
        'declared_height_envelope':probe.get('cap_height_envelope'),
        'candidate_local_cap_corners_m':local.tolist(),'nominal_local_cap_centres_m':nominal.tolist(),
        'axis_convention':'Mounted tool local x transverse; y closing; z axial. Probe already includes actual mount in r6, so do not rotate these offsets again.',
        'prior_check_omission':'endpoint_probe.envelope_fit tests y gap and inferred z center span only; x is reported but not accepted/rejected.',
        'fingers':[]}
    all_selected=[]
    for name,tri in zip(['link7','link8'],parts):
        cross=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0]);area=np.linalg.norm(cross,axis=1)/2
        unit=cross/np.maximum(2*area[:,None],1e-30)
        planar=(abs(unit[:,1])>.999)&(area>1e-12)&(np.ptp(tri[:,:,1],axis=1)<1e-5)
        centres=tri.mean(axis=1);groups=[]
        for y in np.unique(np.round(centres[planar,1],5)):
            selected=planar&(abs(centres[:,1]-y)<6e-6);vertices=tri[selected].reshape(-1,3)
            groups.append({'plane_y_m':float(y),'area_m2':float(area[selected].sum()),
                'triangle_count':int(selected.sum()),'min_xyz_m':vertices.min(axis=0).tolist(),
                'max_xyz_m':vertices.max(axis=0).tolist(),
                'area_weighted_normal_y':float(np.average(unit[selected,1],weights=area[selected])),
                'cap_corner_center_xz_inside_this_plane_triangles':[
                    inside_triangles(point[[0,2]],(tri[selected]-offset)[:,:,[0,2]]) for point in local],
                'nominal_center_xz_inside_this_plane_triangles':[
                    inside_triangles(point[[0,2]],(tri[selected]-offset)[:,:,[0,2]]) for point in nominal]})
        groups.sort(key=lambda row:(abs(row['plane_y_m']),-row['area_m2']))
        # Closest closed-jaw plane to the gap center, retaining all its triangles.
        chosen=groups[0];selected=planar&(abs(centres[:,1]-chosen['plane_y_m'])<6e-6)
        face=tri[selected]-offset;projected=face[:,:,[0,2]];vertices=face.reshape(-1,3)
        xlo,xhi=vertices[:,0].min(),vertices[:,0].max();zlo,zhi=vertices[:,2].min(),vertices[:,2].max()
        entry={'name':name,'source_mesh_sha256':hashlib.sha256((clearance.ASSETS/f'{name}.stl').read_bytes()).hexdigest(),
            'all_planar_y_groups':groups,'selected_inner_face_plane_closed_y_m':chosen['plane_y_m'],
            'selected_face_width_x_m':float(xhi-xlo),'selected_face_x_bounds_about_jaw_m':[float(xlo),float(xhi)],
            'selected_face_z_bounds_about_jaw_m':[float(zlo),float(zhi)],
            'cap_corner_x_interval_margin_m':np.minimum(local[:,0]-xlo,xhi-local[:,0]).tolist(),
            'cap_corner_center_xz_projects_inside_actual_face':[inside_triangles(point[[0,2]],projected) for point in local],
            'nominal_center_xz_projects_inside_actual_face':[inside_triangles(point[[0,2]],projected) for point in nominal],
            'note':'Selected planar mesh face closest to closed gap center; geometry is CAD, not measured compliant contact-pad material.'}
        ray_results=[]
        for point in local:
            hits=closing_ray_hits(point[[0,2]],tri-offset)
            inner=None if not len(hits) else float(hits.max() if name=='link7' else hits.min())
            ray_results.append({'all_closed_mesh_y_intersections_m':hits.tolist(),
                'closest_gap_surface_closed_y_m':inner,
                'note':'A center ray can hit a sloped or recessed surface even outside the closest flat tip pad. No cap surface/finite-area contact is inferred.'})
        entry['cap_corner_closing_ray_actual_mesh_hits']=ray_results
        report['fingers'].append(entry);all_selected.append(projected)
    report['limitations']=['Local x center overlap does not prove finite cap contact area; cap orientation/thickness and actual compliant pads are unmeasured.',
        'Height interval is declared sensitivity, not a measurement bound; calibration error is outside this check.',
        'No extra fit gate, candidate change or hardware command is introduced.']
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,indent=2)+'\n')
    np.savez_compressed(args.output.with_suffix('.npz'),link7_inner_xz=all_selected[0],link8_inner_xz=all_selected[1],cap_corners=local,nominal_cap_centres=nominal)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    fig,axes=plt.subplots(1,2,figsize=(11,5),sharex=True,sharey=True)
    labels=probe['cap_height_envelope']['corner_labels']
    for ax,part,faces,entry in zip(axes,parts,all_selected,report['fingers']):
        ax.add_collection(PolyCollection((part-offset)[:,:,[0,2]]*1000,facecolor='lightgray',edgecolor='none',alpha=.3))
        ax.add_collection(PolyCollection(faces*1000,facecolor='cyan',edgecolor='teal',alpha=.6))
        for point,corner in zip(local,labels):
            ax.scatter(point[0]*1000,point[2]*1000,c='tab:orange' if corner['height_hypothesis_m']<.015 else 'tab:red')
            ax.annotate(f"frame{corner['frame_index']} h={corner['height_hypothesis_m']*1000:g}",(point[0]*1000,point[2]*1000),xytext=(4,4),textcoords='offset points',fontsize=8)
        ax.scatter(nominal[:,0]*1000,nominal[:,2]*1000,c='black',marker='x',label='Nominal cap centres')
        ax.axhline(0,color='black',ls=':',label='Registered jaw reference')
        ax.axhline(tip[2]*1000-offset[2]*1000,color='gray',ls='--')
        ax.set(xlim=(-30,30),ylim=(-20,20),xlabel='Transverse tool x from jaw (mm)',title=entry['name']+' actual mesh x/z projection')
        ax.grid(alpha=.2);ax.set_aspect('equal');ax.legend(fontsize=8,loc='lower right')
    axes[0].set_ylabel('Axial tool z from jaw (mm)')
    fig.suptitle('Cyan: closest opposing inner planar face; gray: whole finger\nCap centres only. Height envelope is hypothetical; this is not measured contact.')
    fig.tight_layout();fig.savefig(args.output.with_suffix('.png'),dpi=140);plt.close(fig)
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
