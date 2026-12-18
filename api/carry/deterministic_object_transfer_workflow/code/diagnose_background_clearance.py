"""Offline depth identity bounds and vertical-offset sensitivity, 2026-10-13.

No points are excluded and no robot is read or moved. A translated frozen sweep
is a diagnostic hypothesis only; a new native IK/path audit remains mandatory.
"""
import argparse,json
from pathlib import Path
import numpy as np
from translate import audit_payload_cloud
from PIL import Image,ImageDraw

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--report',type=Path,required=True)
    p.add_argument('--inspection',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();report=json.loads(a.report.read_text());inspection=json.loads(a.inspection.read_text())
    arrays=dict(np.load(a.report.parent/'payload-sweep.npz'))
    lift=json.loads(Path(report['lift_report']).read_text());jaw=np.asarray(lift['jaw_after']['jaw_point_m'])
    obs=json.loads(Path(report['payload_assumptions']['source_observation']).read_text())
    up=np.asarray(obs['profile']['frame']['vertical_m']);up=up/np.linalg.norm(up)
    normal=np.asarray(obs['camera_to_robot_rotation'])@obs['table_camera']['normal']
    offset=obs['table_camera']['offset_m']-normal@obs['camera_origin_robot_m']
    radius=report['payload_size_bound']['radius_m'];rows=[]
    for point in inspection['nearest_points']:
        distance=float(np.linalg.norm(np.asarray(point['robot_m'])-jaw))
        rows.append({**point,'distance_from_current_jaw_m':distance,
            'beyond_current_attached_target_radius':bool(distance>radius),
            'excess_over_catalog_contact_bound_m':distance-radius})
    variants=[]
    for dz in (0,.02,.03,.04):
        origins=arrays['origins']+up*dz
        audit=audit_payload_cloud(arrays['tool_local'],arrays['cloud'],arrays['rotations'],origins,report['sweep']['margin_m'])
        minimum=float(audit['distances'].min());bottom=float((audit['world_vertices']@normal+offset).min())
        variants.append({'hypothetical_vertical_offset_m':dz,'minimum_clearance_m':minimum,
            'minimum_support_height_m':bottom,'required_margin_m':audit['required_margin_m'],
            'passes_frozen_translated_payload_audit':minimum>=audit['required_margin_m'] and bottom>=audit['required_margin_m']})
    result={'hardware_actions':False,'native_motion_authority':False,'source_report':str(a.report.resolve()),
        'current_jaw_m':jaw.tolist(),'catalog_contact_radius_hypothesis_m':radius,
        'nearest_points':rows,'translated_frozen_sweep_hypotheses':variants,
        'interpretation':'Outside the current radius, a depth point cannot be attributed to attached target using this same catalogue/contact hypothesis; image overlap alone does not authorize removing background depth.'}
    a.output.mkdir(parents=True,exist_ok=False)
    (a.output/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    rgb=Image.fromarray(arrays['rgb']);draw=ImageDraw.Draw(rgb)
    for row in rows:
        x,y=row['raw_uv'];draw.ellipse((x-2,y-2,x+2,y+2),outline='red',width=1)
    rgb.rotate(-90,expand=True).save(a.output/'marked-display.jpg')
    print(json.dumps({'jaw_distances_m':[r['distance_from_current_jaw_m'] for r in rows],
        'radius_m':radius,'all_beyond_target_radius':all(r['beyond_current_attached_target_radius'] for r in rows),
        'translated_frozen_sweep_hypotheses':variants},indent=2))

if __name__=='__main__':main()
