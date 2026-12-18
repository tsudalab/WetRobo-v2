# timed_gripper_close

**Status: in_use**

Public Arm.grip optional elapsed-time minimum-jerk aperture ramp with native guard and settled feedback; flask close adapter defaults to duration_s=1.0.

## Setup

see/molmo_er_grasp/timed_grip_api; physical records run15_timed_grasp/timed_close_metrics.json and fresh_target/close-1791785549216818412/report.json.

## Measured results

Run15 2026-10-12: requested1s, actualcommandramp1.004686806s,28commands,maxgap0.038933454s. Encoder90%observedtravel crossing0.836699–0.874589s after firstcommand; finalratio0.007142857 (~0.5mm), emptygrasp confirmed freshside/overhead images. No native/contact fault. Actualcamera72frames,maxframegap0.277s: http://100.64.0.1:8090/analysis/labowner/actual-side-1791785564778961799.gif .17offline tests passed plus dispatchsmoke.

## Verdict

Timed closure physically validated once; no grasp success. Finger overlap still insufficient; height and along-finger offset uncertain. Actualphysicalcontacttime notmeasured. Post-close retreat extra geometryrefused beforedispatch; armleftclosednearflask.

## Earlier results and verdicts

- 2026-10-12 (labowner, results): 2026-10-12 software-only validation: 10 independent timed-grip tests + 7 flask adapter tests passed; hardware-free public API dispatch smoke passed. Shared hub installation SHA256 72ef9d174a208161842e851a76c424637a86a82cec764a733b26218e2a4ecc99. No hardware commands during validation. Actual physical closing time unmeasured.
- 2026-10-12 (labowner, verdict): Ready for next guarded grasp trial; not yet physically validated and not a successful grasp. Prior close-in-place was empty. Confirm stable aperture with fresh images; resolve arm-response issue before repositioning and lift before reopening.
- 2026-10-12 (labowner, setup): see/molmo_er_grasp/timed_grip_api/README.md; public arm.grip(0,duration_s=1.0), default settle_s=1.2; legacy no-duration callers unchanged.

Tried by labowner on 2026-10-12; last updated by operator 2026-10-13.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/experiments/molmo_er_grasp/timed_grip_api`).

## Update notes (from the weekly refresh)

- 2026-10-12 (labowner): what (as this caller put it): Public Arm.grip elapsed-time aperture ramp with stable feedback, exercised physically on the flask task.
- 2026-10-12 (review, from a session): in_use: Measured command ramp was 1.005 s; sampled 90% encoder travel occurred between 0.837 and 0.875 s. That trial ended at opening ratio 0.00714 and missed the flask. A later approximately one-second closure in a more level pose preceded a visually confirmed 38.113 mm lift. Use for the operator's requested gradual closure; duration alone does not fix insufficient fingertip overlap or demonstrate a grasp.
- 2026-10-13 (review, from a session): tried: Measured command ramp: 1.005 s; sampled 90% encoder travel: 0.837–0.875 s; final opening ratio: 0.00714, consistent with an empty closure. Images showed insufficient fingertip overlap. Use for controlled closure timing, but measure actual travel separately and verify target overlap; a timed ramp does not establish grasp success.
- 2026-10-13 (review, from a session): tried: Software verification reported 17 passing checks, including an independent set of 10 checks. The physical command ramp lasted 1.005 s; sampled 90% encoder travel occurred between 0.837 and 0.875 s. Final opening ratio was 0.00714, consistent with an empty closure, and images showed the cap below the fingertips. Use for controlled closure timing, but establish fingertip overlap and verify the object visually before claiming a grasp.
- 2026-10-13 (review, from a session): in_use: Hardware measured a 1.005 s command ramp and approximately 0.85 s to 90% of encoder travel. The initial timed trial closed to approximately 0.5 mm and missed the flask; later trials succeeded after pose and grasp-depth corrections. Use for gradual closure, while measuring actual finger motion and verifying the object visually; timing does not correct grasp geometry.
