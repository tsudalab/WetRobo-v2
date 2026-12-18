# Pointing trials and promotion, 2026-10-27

Goal remains repeated complete microscope/table legs within ten seconds each.
Previous turn made progress: native aperture comparison811 resolved a mistaken
static white marker, and812 measured negative roll response. This turn also
changed physical state; it is not a no-progress or blocked turn.

## Promotion requested by the operator

Operator: "10秒で完了していなくても、失敗してないなら申請して".
Successful transfer composition already has pending20261025-labowner-dfb5b0.
Requested the new successful actual-moving-finger-review composition811 as
20261027-labowner-f5edff, eight committed paths, request-time tests5passed.
Code6149fc3b; evidence1d13ee15. This shares successful aperture/camera review,
not failed or unverified alignment and not unattended ten-second cycles.

## 813: level-prioritized jaw-preserving pointing

Existing TopGrasp -> HubPointingAlignmentAdapter ran from fresh state using
explicit20/40/55/70degree tilt hypotheses. Native target reached, tool-axis
error0.6degrees. Selected70degree tilt/270degree azimuth; modeled closing-axis
tilt8.250degrees. Actual head image distinguishes both moving fingers; their
selected distal line was90degrees and body reference47.726degrees, difference
42.274degrees. Manual endpoints have about5pixel uncertainty. No grasp occurred.
Sources: face813/face-direction-correction-1793080507227214559/report.json,
snapshot-1793080604740776330.png. Root-based before measurement and distal after
measurement are different landmarks, so their angle difference is not a clean
tracked-response estimate. Do not use813 as a secant calibration without resolving
that correspondence.

## 814: direction-prioritized pointing

Continued through existing --continue-args, preserving nested receipts. Current
actual distal selections supplied the correction. Selected55degree tilt,
300degree azimuth, predicted image error-1.745degrees. Native motion completed
with axis error0.0degrees and position residual4.02mm; within_tolerance=false.
After images show the empty open hand above independently supported stage flask.
Upper distal endpoint becomes partly occluded/projected against microscope
housing; final alignment remains unverified. No close, release or carry followed.
Sources: face814/face-direction-correction-1793080758210089240/pointing_motion/report.json
and after/report.json; snapshot-1793080841919549637.png.

The outer process session50123 ended with exit143 while waiting on image review.
Its PID1440967 is absent. The cause of termination is not established; do not
call it a hardware contact or assume the motion failed to dispatch. The stored
report still says dispatching, but contains the completed native result and
all-camera after capture. The subsequently written after-selection file was not
consumed. Do not restart the old run or replay its motion.

Fresh arm_status at1793081074.65 confirms moving=false, open0.9957,
q=[-0.65139,1.71459,-1.61474,0.18858,0.61303,-2.07473],
ee=[0.3309,-0.0279,1.0966], torque headroom2.024Nm, own lease active.
These are historical measurements, not next-run targets. Start the next action
from fresh observations. No pending continuation files for814; no motion process
remains. Camera/mount calibration unchanged. A new contact/landmark review or
existing aperture comparison can resolve actual fingertips from another view;
do not reinterpret the model's direction success as a verified body grasp.
