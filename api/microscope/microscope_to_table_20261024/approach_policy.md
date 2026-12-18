# Current operator steering, 2026-10-24

Original objective remains microscope/table flask transfer in both directions,
with a target of ten seconds per direction. No completed transfer is established.

The operator explicitly requested: use RealSense; disambiguate the multiple
flasks; inspect between small moves during the final downward approach; combine
movement through clearly empty intermediate space. This supersedes the general
AGENTS guidance against incremental inspection for the final approach here.

RealSense RGB and camera-frame depth/table heights are available. Its robot-frame
registration remains refused; no old transform is used or replaced. Head and side
native calibrations were approved and passed held-out tests this session.

The large broad-shouldered flask was selected consistently after discovering an
earlier head/side pairing of different flasks. A75mm final descent in descent350
pushed its cap sideways. The arm remained open; the collision was marked at
1792825586.2788677. lift351 cleared it vertically. No closure or grasp occurred.

Local head image map344 passed. RS353 affine held-out error2.372px failed its2px
experiment criterion; the similarity model reduced extrapolation of wrist
features to the tip, with held-out error1.077px. rs356 real hover correction
ended around3px from its image goal, with3.89px predicted-motion error: image
alignment alone did not resolve the depth difference. RS357 measured selected
finger surfaces at camera depths682/635mm, cap690mm; these surfaces need review
and are not a certified physical jaw centre. depth358 uses a30mm reverse of the
observed transverse direction as a correction hypothesis, not a new calibration.

Continue with short reviewed final descents and unchanged own-lease/public motion
APIs. During free travel use a single target; native streaming may still segment
internally. Never claim task completion from a calibration or controller receipt.

After depth358, descent359 requested20mm and left the flask stationary. The next
15mm request (descent360) achieved only about6.7mm vertical travel and visibly
tilted the flask; contact was marked at1792826385.5646946. lift361 retreated50mm,
and all-camera imagery confirmed the flask returned to the table. The selected
outer fingertip depth surfaces must not be equated to the physical gap centre.

Aperture diagnostic at fixed arm pose: aperture363_half requested0.5 and read
0.502857 (displayed35.1mm); aperture364_open requested1 and read0.991429
(displayed69.3mm). The image gap is visually much narrower/foreshortened than
that display suggests, and cannot yet be certified as accepting the cap. An
operator question asks whether the actual open gap admits the large pink cap;
await the observation, do not silently assume a hardware fault or invert mapping.
Current arm remains empty above the table at lift361 pose; no wrist roll executed.
Public adapter units match manufacturer0.001mm stroke documentation; the older
installed SDK docstring says degrees, a corrected upstream documentation issue:
https://github.com/agilexrobotics/piper_sdk/blob/master/asserts/V2/INTERFACE_V2.MD
https://github.com/agilexrobotics/piper_sdk/releases
