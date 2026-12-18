"""Summarize archived bounded contact-search observations without hardware access.

First reviewed 2026-10-18. Reproduces original pixels and measured probe results;
load events never count as contact or grasp confirmation. The run12 crop is an
explicit display selection and must be changed for a different scene.
"""
import argparse,json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--run',type=Path,required=True)
p.add_argument('--publish',type=Path,required=True)
p.add_argument('--crop',nargs=4,type=int,required=True)
a=p.parse_args()
entries=[('nudge01','Before first descent'),('probe01/observation','After load stop: contact UNCONFIRMED'),
         ('probe01_retreat','Open-hand retreat'),('deeper02','20 mm deeper candidate; descent REFUSED')]
font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',18)
canvas=Image.new('RGB',(1200,1000),'white')
for i,(folder,label) in enumerate(entries):
    source=a.run/folder
    original=Image.open(source/'upright.png')
    crop=original.crop(tuple(a.crop)).resize((580,435),Image.Resampling.NEAREST)
    x=(i%2)*600;y=(i//2)*500
    canvas.paste(crop,(x+10,y+55))
    draw=ImageDraw.Draw(canvas)
    draw.text((x+10,y+8),label,font=font,fill='black')
    report=json.loads((source/'report.json').read_text())
    draw.text((x+10,y+31),f"Frame {report['frame_s']:.3f}; fingers remain open",font=font,fill='black')
name='contact-search-run12-review.png'
canvas.save(a.run/name);canvas.save(a.publish/name)
probe=json.loads((a.run/'probe01/report.json').read_text())['operation']
refused=json.loads((a.run/'probe02a/report.json').read_text())
retreat=json.loads((a.run/'probe01_retreat_checked_move/report.json').read_text())
deeper=json.loads((a.run/'deeper02_move/report.json').read_text())
up=np.asarray(json.loads((a.run/'start/report.json').read_text())['vertical'],float)
up/=np.linalg.norm(up)
retreat_delta=np.asarray(retreat['after']['ee_xyz_m'])-retreat['before']['ee_xyz_m']
deeper_delta=np.asarray(deeper['after']['ee_xyz_m'])-deeper['before']['ee_xyz_m']
outcome=dict(status='interrupted_contact_not_confirmed',
    camera='side',overhead_used=False,gripper_closed=False,grasp_confirmed=False,
    first_probe=dict(requested_descent_m=probe['plan']['max_descent_m'],
        measured_at_stop=probe['measured_at_stop'],status=probe['status'],
        event=probe['detector']['event'],post_hold_assessment=probe['post_hold_assessment'],
        visual_review='Left visible distal tip approaches cap/neck/body rim in projection; opposite finger remains above the far contour. Actual depth contact unresolved. No verified target displacement.'),
    recovery_before_next_candidate=dict(measured_flange_vertical_retreat_m=float(retreat_delta@up),
        measured_flange_search_displacement_m=float(np.linalg.norm(deeper_delta)),
        basis='Rounded measured flange feedback in motion receipts; not independent external metrology.'),
    second_candidate=dict(translation_plan='deeper02_plan.json',motion='deeper02_move/report.json',
        descent_dispatched=refused['error_report']['dispatch_attempted'],error=refused['error'],
        blocking_pixels='probe02a/path_blockers.json',
        visual_review='Two blocker pixels are on white microscope support, not robot self or authorized target; not excluded.'),
    shallower_candidate=dict(motion='shallower03_move/report.json',dispatched=False,
        reason='Current start below normal 20mm clearance in both geometric checks.'),
    changes='Runtime horizontal camera-depth search offset helper; optional bounded tilt for body hover; clear-pointing staging planner. No shared hardware profile, transform, torque/tracking/workspace/lease guard edits.',
    final_state_pending='Read park/report.json and lease_release.json; do not infer success from a park request.',
    review_image_url='http://100.64.0.1:8090/analysis/labowner/'+name)
if (a.run/'lease_release.json').exists():
    release=json.loads((a.run/'lease_release.json').read_text())
    outcome.pop('final_state_pending')
    outcome['final_state']=dict(lease_released=release['released'],native_zero_reached=release['native_zero_reached'],
        worst_joint_error_rad=release['worst_joint_error_rad'],feedback=release['before'],
        visual_review='Empty open gripper folded/stopped; small flask still on source table. No exact-zero claim.')
(a.run/'outcome.json').write_text(json.dumps(outcome,indent=2)+'\n')
print(json.dumps(outcome,indent=2))
