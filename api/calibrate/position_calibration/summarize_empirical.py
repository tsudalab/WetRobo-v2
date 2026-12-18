"""Summarize observed local visual prediction and reached image goal, 2026-10-16.

Reads frozen fit, probe command and independent optical observation. Does not
turn pixel error into unmeasured metric accuracy or certify a flask transfer.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--run',type=Path,required=True)
    a=p.parse_args()
    fit=json.loads((a.run/'validated_direct_affine/report.json').read_text())
    goal=json.loads((a.run/'image_goal01/report.json').read_text())
    check=json.loads((a.run/'image_goal_check/report.json').read_text())
    last=check['rows'][-1];error=float(np.linalg.norm(np.array(last['anchor_px'])-goal['target_image_px']))
    observation=json.loads((Path(last['capture'])/'report.json').read_text())
    image=Image.open(Path(last['capture'])/'raw.png');draw=ImageDraw.Draw(image)
    for xy,color in [(goal['target_image_px'],'cyan'),(last['anchor_px'],'red')]:
        x,y=xy;draw.ellipse([x-5,y-5,x+5,y+5],outline=color,width=2)
    image=image.rotate(-observation['rotation_cw_deg'],expand=True)
    ImageDraw.Draw(image).text((12,12),f'ACTUAL IMAGE / cyan: goal / red: tracked jaw region / error {error:.2f} px',fill='yellow',stroke_width=2,stroke_fill='black')
    image.save(a.run/'image_goal_result.png');image.save(a.hub_root/'state/analysis/labowner'/'empirical-image-goal-result.jpg')
    baseline=json.loads((Path(fit['baseline'])/'report.json').read_text())
    result=dict(task='empirical local image-motion calibration',fit_rank=fit['motion_rank'],
        held_out_prediction_error_px=fit['rows'][-1]['prediction_error_px'],
        image_goal_error_px=error,probe_model_prediction_error_px=last['prediction_error_px'],
        observed_probe_feature_inliers=last['inliers'],probe_tracking_p95_px=last['tracking_p95_px'],
        maximum_background_shift_px=max(r['background']['maximum_camera_shift_px'] for r in check['rows']),
        first_observation_to_probe_s=observation['frame_s']-baseline['frame_s'],
        image_goal_test_passed=bool(error<=2 and last['inliers']>=8 and last['background']['ok']),
        acceptance='2 px image-goal tolerance is an experiment criterion, not metric calibration accuracy',
        global_camera_calibration_registered=False,flask_transferred=False,
        evidence_image='http://100.64.0.1:8090/analysis/labowner/empirical-image-goal-result.jpg')
    (a.run/'summary.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))

if __name__=='__main__':main()
