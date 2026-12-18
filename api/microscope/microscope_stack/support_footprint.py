"""Read-only support polygon hypothesis audit, first reviewed 2026-10-17.

Normalized upright polygons are manually reviewed visible top-face boundaries.
Intersect each ray with its measured height hypothesis; report footprint sizes,
predicted placement overlap, and publish the exact selections. Not a depth proof
of transparent top surfaces or a substitute for supported-release observation.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image,ImageDraw
from scipy.spatial import ConvexHull


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--paired',type=Path,required=True)
    p.add_argument('--level',type=Path,required=True)
    p.add_argument('--index',type=int,required=True)
    p.add_argument('--selection',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub import vision,identity,registry
    from hub.motion import Arm
    paired=json.loads(a.paired.read_text());chosen=next(c for c in json.loads(a.level.read_text()) if c['source_index']==a.index)
    selection=json.loads(a.selection.read_text());arm=Arm(paired['before']['arm'])
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    arm.ik.update_configuration(paired['candidates'][a.index]['source_plan']['nominal_terminal_q'])
    sr=arm.ik.forward_kinematics().rotation().as_matrix()
    arm.ik.update_configuration(chosen['plan']['nominal_terminal_q'])
    dr=arm.ik.forward_kinematics().rotation().as_matrix();delta=dr@sr.T
    a.output.mkdir(parents=True,exist_ok=False);polygons={};measures={}
    for name in ('source','destination'):
        report=json.loads(Path(paired[name]).read_text());obs=Path(report['observation'])
        metadata=json.loads((obs/'report.json').read_text());data=np.load(obs/'frame.npz')
        rotation=metadata['rotation_cw_deg'];assert rotation==90,'Upright inverse currently supports only observed 90-degree camera'
        rgb=data['rgb'];h,w=rgb.shape[:2];fx,fy,cx,cy=data['intrinsics']
        upright=Image.fromarray(rgb).rotate(-rotation,expand=True);draw=ImageDraw.Draw(upright)
        normalized=np.array(selection[name]);pixels=normalized*[upright.width-1,upright.height-1]
        draw.polygon([tuple(v) for v in pixels],outline='yellow',width=2)
        draw.text(tuple(pixels[0]),name,fill='yellow')
        upright.save(a.output/f'{name}.png')
        upright.save(registry.ROOT/'state/analysis'/identity.current_member()/f'stack-{name}-{int(metadata["frame_s"]*1000)}.png')
        raw=np.column_stack([pixels[:,1],h-1-pixels[:,0]])
        rays=np.column_stack([(raw[:,0]-cx)/fx,(raw[:,1]-cy)/fy,np.ones(len(raw))])
        height=report['selections']['body_front_hypothesis']['body_height_m']
        normal=np.array(report['camera_normal_from_registered_vertical']);offset=report['pooled_offset_median_m']+height
        points=vision.to_robot(metadata['camera'],rays*(offset/(rays@normal))[:,None])
        polygons[name]=points-height*up if name=='source' else points
        measures[name]=dict(top_corners_robot_m=points.tolist(),height_hypothesis_m=height,
            edge_lengths_m=np.linalg.norm(np.roll(points,-1,axis=0)-points,axis=1).tolist(),
            centre_robot_m=polygons[name].mean(axis=0).tolist())
    destination=np.array(paired['destination_centre_robot_m'])
    placed=(polygons['source']-paired['source_centre_robot_m'])@delta.T+destination
    tangent=np.array([1.,0.,0.]);tangent-=up*(tangent@up);tangent/=np.linalg.norm(tangent)
    basis=np.array([tangent,np.cross(up,tangent)]).T
    support=polygons['destination']@basis;support=support[ConvexHull(support).vertices]
    edges=np.roll(support,-1,axis=0)-support
    def margins(points):
        rel=points@basis
        return [[float(np.cross(e,x-v)/np.linalg.norm(e)) for v,e in zip(support,edges)] for x in rel]
    report=dict(selection=selection,measurements=measures,placed_corners_robot_m=placed.tolist(),
        boundary_margins_m=margins(placed),centre_margins_m=margins(placed.mean(axis=0)[None]),
        minimum_corner_margin_m=float(np.min(margins(placed))),
        limitation='Manual transparent top contours plus support-plane hypotheses; uncertainty not certified. Negative means predicted overhang, not guaranteed instability.',motion_commanded=False)
    (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))


if __name__=='__main__':main()
