# Visual support with native contact evidence

`release_reviewed_support.py --visual-contact-support CONTACT_RECEIPT` extends
the existing supported-release adapter. Supply the same current `--views` and
explicit `--review` as the earlier routes. The current image review establishes
the support judgment; the native contact receipt is preserved without relabeling
an unclassified load event as a confirmed contact. No operator quote, model plane
height or calibrated contact force is fabricated. Opening still calls the public
guarded gripper API, then publishes actual post-release imagery.

The adapter is import-safe, and `visual_contact_evidence` can be tested without
an arm. Two offline regressions preserve ambiguous/missing load classifications.

Physical trial on2026-10-24: contact503 recorded14.272mm descent and a signed
joint3 load event, but classified it as `load_event_unclassified`. Current
support505 head/side/RealSense images showed the broad flask body on the stage.
release506 used this new route; opening/capture took5.644s. The three post-release
images showed the flask retained on the stage. The independent retreat507 image
then showed empty fingers clear and the flask still on the stage. This verifies
this support-review/release route, not the full ten-second microscope transfer.

Evidence in `experiments/microscope_to_table_20261024/`:

- `contact503/report.json`, `support505/report.json`, `release506_review.json`
- `release506/report.json`, `release506/views/report.json`
- `retreat507/move/move/views/report.json`

Post-release image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792851856375482058.png

A later, separate regrasp attempt510 displaced the flask. That failure must not
be erased by the successful earlier release. The visual route remains dependent
on an actual current support review and post-opening retention verification.

Second physical verification, small flask: close531 and lift532 established a
real grasp. Fitted native carry540 brought it over the stage. Contact541/543
reported early unclassified load events; those alone did not establish support.
Seat544's additional native descent and its original-pixel side/RealSense crops
showed the broad bottom meeting the stage. Fresh support546 confirmed the same
state. Release547 used the visual-contact route and opened from0.3771 to0.99;
opening, settling and all-camera capture took5.302s. Retreat548 then lifted the
empty fingers clear, with the small flask independently remaining on the stage.
The first release545 attempt used expired evidence and commanded no motion.

Additional evidence: `seat544/move/move/views/report.json`,
`support546/views/report.json`, `release547_review.json`, `release547/report.json`,
and `retreat548/move/move/views/report.json` under the same experiment directory.
Final verification image:
http://100.64.0.1:8090/analysis/labowner/snapshot-1792855377340006658.png
This still does not establish a ten-second complete transfer or automatic support
classification. The current object is a smaller flask than in release506.
