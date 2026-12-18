# How accurately can arm4 place a point on the left table?

Firstbench, 15–16 December 2026 JST. [Landmark crops](results/landmarks.jpg) · [All 48 comparisons with scatter, depth coverage, timing and achieved heights](results/TABLE.md) · [CSV](results/summary.csv) · [individual trials](results/measurements.json) · [projection and freshness checks](results/audit.json).

Each cell gives **mean horizontal distance / mean absolute vertical error**, in millimetres, over five fresh frames or pairs. The two cap columns use less certain contact references. A dash means no estimate. H means known height was supplied, so the vertical error is zero by construction.

| Method | Hole A | Hole B | Blue cap | Clear face | Pink cap | Table mark |
|---|---:|---:|---:|---:|---:|---:|
| a · Front + side | 182.8 / 41.9 | 182.0 / 49.8 | 87.8 / 9.6 | 163.0 / 31.8 | 85.0 / 4.8 | 168.2 / 48.9 |
| b · Orbbec depth | — | — | 614.0 / 212.8 | — | 681.5 / 251.3 | — |
| c · Front + height | 175.0 / H | 185.1 / H | 100.2 / H | 162.2 / H | 114.3 / H | 183.7 / H |
| d · D405 at about 25 cm | 4.5 / 7.6 | 3.7 / 3.7 | 15.4 / 0.4 | 27.9 / 37.2 | 2.0 / 1.1 | 3.7 / 2.6 |
| e · D405 at about 12 cm | 2.1 / 0.8 | 5.6 / 5.4 | 11.7 / 3.7 | 51.8 / 52.3 | 3.2 / 0.8 | 1.7 / 2.2 |
| f · Module2 + height | 1.1 / H | 1.2 / H | 16.8 / H | 11.7 / H | 6.0 / H | 3.3 / H |
| g · D405 colour stereo | 7.0 / 1.3 | 2.2 / 0.5 | 15.4 / 2.5 | 4.7 / 4.9 | 2.5 / 0.7 | 2.7 / 2.8 |
| h · Fixed → far D405 | 4.5 / 7.6 | — | 15.4 / 0.4 | 27.9 / 37.2 | 2.0 / 1.1 | — |

For opaque objects, use one D405 depth view at about 25 cm and check the selected feature before coming closer.  
For clear plastic, use two D405 colour views of the same physical feature, which gave 4.7 mm horizontal and 4.9 mm vertical error on the flask.  
The wrist D405 gave a local 3D measurement within a few millimetres on most opaque landmarks and allowed colour stereo when depth saw through the plastic.

## What the numbers measure

* This tests the cameras **as installed**, including pose registration, arm kinematics and landmark selection. The accepted arm4 records were used unchanged. Reprojecting their original marked samples with this run’s intrinsics gave 2.35 px RMS for front, 0.93 for side and 1.71 for Orbbec. Reprojecting today’s six references missed by 117–156 px in front and 4–13 px in side. The three reviewed Orbbec landmarks missed by 111–123 px. That discrepancy warrants checking the fixed mounts and registrations before using these estimates for motion. This experiment does not isolate the cause.
* I used the upright colour image for every method. I visually marked the same physical landmark once per stationary view, then registered a 39 × 39 pixel patch in every frame by normalized cross-correlation with ±8 px search and quadratic subpixel refinement. The [selections](results/selections.json) are in upright pixels. A and B are the arm4 and arm3 ends of the front row. The other picks are the centres of the cap tops, midpoint of the lying flask’s broad upper face and a small black triangular spot in front of the green rack. The substitutes were the arm4-side large blue cap in the blue rack and the clear flask lying beside the red rack. The upright pink-capped flask is at the tray edge.
* The frames have distinct timestamps and hashes within each burst. Methods share frames when they use the same view. The repeats quantify image and depth noise at fixed poses, excluding repeat annotation, motion, calibration and systematic reference errors. Horizontal scatter is √(sample variance X + sample variance Y). Vertical scatter is sample SD of Z. Small scatter can coexist with a large displacement. The number of estimates counts numerical returns, including wrong surfaces and inconsistent ray pairs.
* For a and g the point minimizes squared distances to both rays, using no depth. For c and f each ray meets the plane at that target’s mean touched Z, an ideal known-height input. For b, d and e use median valid aligned axial depth in the 7 × 7 patch centred on the pick. Valid means finite and between 0.05 and 5 m. Fractions cover 245 pixels per view over five frames. A hole can return the interior instead of deck height. The clear face gave 100% far returns despite a 37.2 mm vertical miss, 29.0% near returns and 0% on Orbbec. Orbbec did not resolve either opening or the mark at grazing incidence. Its cap patches had only 14.3% and 9.0% returns, consistent with background contamination.
* For h I replayed each paired fixed estimate into the actual far wrist pose. I required an in-frame projection to seed the handoff, associated the reviewed landmark anywhere in that frame, then applied the full pixel and axial depth correction. Hole B and the mark projected above the frame in all repeats. For the other four, the final point equals d by design. This measures a reviewed handoff with the existing hovers, not autonomous acquisition from a blind move to the coarse point. The wrist could independently see all six.
* Seconds per measurement include broker wait, frame read and storage, matching and reconstruction. Concurrent fixed views use the slower wait, two wrist views use both waits and h adds the wrist wait to the fixed pair. Review, offline file reload, robot travel and settling are excluded. The [timing table](results/TABLE.md) also gives actual approach durations. The far views were 238–254 mm above their references and the near views 94–142 mm. Motion stereo used 56–166 mm camera baselines.

## Reference and calibration limits

The runner read the arm profile’s vertical and table origin and computed the closed-tip midpoint with `tic.tip_of` from recorded joints at onset. Each approach had a wrist image before lowering, with the firm-contact stop retained. Coordinates below are in mm, with level X, Y = up × X and Z above the profile table. They are observations, never replay goals.

| Target | X | Y | Z | Reference evidence |
|---|---:|---:|---:|---|
| A | 65.48 | −669.31 | 37.68 | Deck contact, then −1 long and −1.5 short pitches |
| B | 68.35 | −866.05 | 29.03 | Deck contact, then +2 long and −1 short pitches |
| Blue | 399.12 | −553.93 | 124.67 | Image and load review at 3.30 s, off-centre |
| Clear | 146.28 | −514.24 | 27.04 | Two detected contacts, 1.50 mm horizontal and 0.18 mm vertical apart |
| Pink | 452.49 | −822.03 | 100.68 | Image and motion review at 3.44 s |
| Mark | 125.38 | −895.93 | 2.78 | Two detected contacts, 2.79 mm horizontal and 0.86 mm vertical apart |

The two cap descents ended without a full automatic stall. The side and wrist images show contact, and the saved traces show slowing and a sustained load change, stronger for blue than pink. I selected the onset retrospectively and lifted without pressing farther. Treat both rows as provisional. On blue the measured tip moved about 10.6 mm horizontally from the pre-descent reading, toward the rim. Its 12–17 mm wrist differences can include substantial reference offset. A tilted closed gripper also touches first at an edge. Good repeatability on the flat marks does not establish absolute accuracy or independently certify a feature centre.

The deck offsets were read to about half a pitch from the wrist view and tip motion, using the fitted grid direction and nominal 12.9 mm pitch. A half-pitch is 6.45 mm. The resulting horizontal span was 196.8 mm versus 193.5 mm nominal for 15 intervals. The two deck readings differed by 8.6 mm vertically. The rack bridged a support and **rocked on the attempted repeat at A**. I logged the event, lifted vertically, excluded that descent and used the clear flask for the second repeat pair. The first clear descent with no detected stop was also excluded. In the final side image the two rack patches had shifted about 0.9 and 1.1 pixels relative to the beginning. The apparatus was upright, but subpixel or small physical changes cannot be excluded. All scored rack views preceded the rocking. Only arm4 was leased, renewed, parked to zero and released.

The [D405 hand-eye file](results/handeye.json) gives the optical-to-link6 matrix with translation in mm, frame intrinsics, observations and residuals. Ten translated and tilted flange poses contributed 589 ellipse centres. A robust joint pinhole fit optimized the camera pose and horizontal lattice, with dominant table planes constraining height. Radial RMS was **1.87 px fitted, 2.32 px leaving out one pose at a time**, and **3.08 mm table height RMS**. The model uses the frame pinhole parameters without an additional distortion correction. The [module2 fit](results/module.json) used six partial grid views with a shared focal length and regularized principal point, giving 8.56 px RMS. The two wrist methods share grid geometry and some reference alignment information. Neither wrist fit was installed in the hub.
