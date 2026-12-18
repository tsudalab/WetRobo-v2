"""Read saved roll commissioning evidence and CAD endpoint error bounds.

Created 2026-10-12. Read-only with respect to API/profile/hardware; writes only
this diagnostic report. No motion, state acquisition, capture or Arm creation.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--run',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    sys.path.insert(0,str(a.hub_root));from hub import clearance
    trial=json.loads((a.run/'trial/report.json').read_text());after=json.loads((a.run/'after/report.json').read_text())
    plan=trial['refusal_report']['plan'];segment=trial['refusal_report']['segments'][-1]
    tolerance=float(np.radians(.5));rows=[]
    for ratio in (plan['gripper_ratio'],1.):
        parts=clearance.tool_parts(ratio)
        for name,vertices in zip(('housing','fingers','combined'),(*parts,np.vstack(parts))):
            radius=np.linalg.norm(vertices[:,:2],axis=1).max()
            fullradius=np.linalg.norm(vertices,axis=1).max()
            rows.append({'opening_ratio':ratio,'part':name,'max_distance_to_roll_axis_m':float(radius),
                'max_distance_to_flange_m':float(fullradius),
                'endpoint_bound_0p5deg_pure_roll_m':float(2*radius*np.sin(tolerance/2)),
                'actual_residual_pure_roll_bound_m':float(2*radius*np.sin(abs(segment['joint6_residual_rad'])/2)),
                'general_rotation_about_flange_bound_0p5deg_m':float(2*fullradius*np.sin(tolerance/2))})
    log=Path(segment['stream']['log']);native=[json.loads(line) for line in log.read_text().splitlines() if line.strip()]
    final=native[-1]
    measured=np.array(segment['measured_q_rad']);post=np.array(after['before']['q_rad'])
    result={'hardware_calls':False,'api_or_profile_edited':False,'angle_tolerance_deg':.5,
        'proposed_joint6_endpoint_tolerance_rad':tolerance,
        'original_joint6_tolerance_rad':.005,'measured_segment':segment,
        'achieved_fraction':segment['joint6_response_rad']/trial['angle_rad'],
        'CAD_bounds':rows,'native_log_last_record':final,
        'later_image_time_after_trial_finished_s':after['frames'][0]['frame_unix_s']-trial['finished_unix_s'],
        'later_state_max_difference_from_segment_rad':float(np.max(abs(post-measured))),
        'later_before_after_max_difference_rad':after['max_joint_change_rad'],
        'later_state_rounding_rad':.00001,
        'scope':['Maps pure sixth-axis residual to the existing full-orientation threshold; not a torque or tracking limit change.',
                 'Observed underrotation lies inside the already-swept angular interval; does not add geometric sweep extent.',
                 'Possible endpoint overrotation uses the roll-axis radius, not full flange distance. Existing 1mm allowance covers only pure-q6 endpoint error here.',
                 'General orientation drift, jaw translation, camera error and mesh mismatch do not share that pure-roll bound.',
                 'Later rounded state agrees with measured endpoint to quantization; this is not continuous hold telemetry.']}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))


if __name__=='__main__':main()
