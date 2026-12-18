# Can arm4 grasp from a single FoundationStereo image?

**No for the combined task.** The pink cap was within 5 mm at both ranges, but FoundationStereo placed the clear flask face 30.6–32.9 mm from the touched point, so I did not attempt any grasps.

Left table, arm4 only, 16 December 2026 JST. [Marked points, contact pictures and folded arm](results/evidence.html) · [CSV](results/summary.csv) · [Every frame and reference](results/measurements.json) · [Correction checks](results/diagnostics.json).

The clearest failure was also one of the most repeatable measurements. FoundationStereo returned depth at **100% of the sampled pixels** on the clear face. Its five estimates scattered by just 0.3 mm per view, but their mean heights were about −2.3 and +0.6 mm relative to the table model. The fingers touched the top at +24.3 mm. This is consistent with measuring the support through the plastic. Native depth did worse there. On the cap the methods were similar. The solid web between rack holes was much easier than locating the opening at deck height.

For opaque surfaces I would use D405 native depth or FoundationStereo, selecting a solid feature. For clear bodies I would use two views of a visible edge or moulded feature and verify the result before closing. A single image looks promising for this cap, but there is **no measured grasp success rate** in this study.

## Five paired exposures per landmark and range

Range is the measured straight-line distance from the camera centre to the tactile reference. Far views were 229–258 mm and near views 120–159 mm. FS means FoundationStereo. All distances and errors are in mm.

* **Δx, Δy, Δz** is the mean estimate minus reference in arm4’s original robot axes. Robot z is tilted. **H** and **V** are the mean horizontal distance and mean absolute vertical error resolved using the arm profile’s up vector. **3D** is the mean Euclidean error, used for the 5 mm decision at each range.
* **SD** is the root sum of the three sample variances of position, in mm after taking the square root. **Valid** is the fraction of 245 patch pixels with positive finite depth. **Frames** counts exposures producing a point. The patch median can exist with partial coverage. Spread measures repeatability at a stationary pose, excluding the uncertainty of the reference.

| Landmark | Range mm | Depth | Δx, Δy, Δz mm | H | V | 3D | SD | Valid | Frames |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| Table mark | 235 | Native | -2.4, -1.5, +3.9 | 4.5 | 1.7 | 4.9 | 1.0 | 100.0% | 5/5 |
| Table mark | 235 | FS | -2.3, -1.3, +4.1 | 4.5 | 2.0 | 4.9 | 0.3 | 100.0% | 5/5 |
| Table mark | 139 | Native | -2.8, -2.8, +2.0 | 4.4 | 0.6 | 4.4 | 0.3 | 100.0% | 5/5 |
| Table mark | 139 | FS | -2.9, -2.8, +1.7 | 4.3 | 0.7 | 4.4 | 0.1 | 100.0% | 5/5 |
| Rack hole | 234 | Native | -1.8, -0.9, -0.8 | 1.8 | 1.2 | 2.2 | 0.5 | 100.0% | 5/5 |
| Rack hole | 234 | FS | -4.9, -4.1, -4.5 | 4.9 | 6.1 | 7.8 | 0.3 | 100.0% | 5/5 |
| Rack hole | 126 | Native | -3.7, -1.8, -7.0 | 5.2 | 6.2 | 8.1 | 1.1 | 99.2% | 5/5 |
| Rack hole | 126 | FS | -4.6, -2.3, -9.9 | 7.1 | 8.6 | 11.2 | 0.9 | 100.0% | 5/5 |
| Rack web | 240 | Native | -1.0, -1.3, -0.5 | 1.2 | 1.3 | 1.7 | 0.6 | 100.0% | 5/5 |
| Rack web | 240 | FS | -0.4, -0.8, +0.3 | 0.8 | 0.4 | 0.9 | 0.1 | 100.0% | 5/5 |
| Rack web | 140 | Native | -1.3, -0.5, -0.3 | 1.3 | 0.5 | 1.4 | 0.1 | 100.0% | 5/5 |
| Rack web | 140 | FS | -1.5, -0.5, -0.8 | 1.5 | 0.9 | 1.7 | 0.1 | 100.0% | 5/5 |
| Pink cap | 230 | Native | +1.1, +0.4, -1.8 | 1.9 | 1.0 | 2.3 | 0.8 | 100.0% | 5/5 |
| Pink cap | 230 | FS | +1.5, +1.1, -1.2 | 2.2 | 0.7 | 2.3 | 0.9 | 100.0% | 5/5 |
| Pink cap | 120 | Native | +2.3, +0.8, +0.1 | 2.3 | 0.7 | 2.4 | 0.1 | 100.0% | 5/5 |
| Pink cap | 120 | FS | +3.0, +1.7, +0.9 | 3.0 | 1.8 | 3.5 | 0.1 | 100.0% | 5/5 |
| Clear face | 247 | Native | -15.2, -28.9, -15.4 | 17.9 | 31.3 | 36.1 | 2.7 | 69.4% | 5/5 |
| Clear face | 247 | FS | -12.7, -24.6, -13.0 | 15.1 | 26.6 | 30.6 | 0.3 | 100.0% | 5/5 |
| Clear face | 144 | Native | -32.4, -40.3, -14.2 | 37.3 | 38.5 | 53.6 | 0.8 | 99.6% | 5/5 |
| Clear face | 144 | FS | -19.7, -24.9, -8.7 | 22.8 | 23.7 | 32.9 | 0.3 | 100.0% | 5/5 |
| Clear edge | 258 | Native | -20.1, -25.1, -13.1 | 21.8 | 27.0 | 34.7 | 3.3 | 93.1% | 5/5 |
| Clear edge | 258 | FS | -8.0, -7.7, -4.2 | 8.4 | 8.4 | 11.9 | 1.2 | 100.0% | 5/5 |
| Clear edge | 159 | Native | -8.3, -5.4, -1.5 | 8.7 | 4.8 | 10.0 | 0.3 | 95.5% | 5/5 |
| Clear edge | 159 | FS | -8.5, -5.6, -1.6 | 8.9 | 5.0 | 10.3 | 0.2 | 100.0% | 5/5 |
| Clear tube | 229 | Native | +2.4, -8.4, -3.9 | 4.1 | 8.7 | 9.6 | 1.1 | 58.0% | 5/5 |
| Clear tube | 229 | FS | +3.5, -6.3, -1.9 | 4.7 | 5.8 | 7.5 | 0.8 | 100.0% | 5/5 |
| Clear tube | 145 | Native | +0.3, -8.5, -5.7 | 2.0 | 10.0 | 10.2 | 0.3 | 100.0% | 5/5 |
| Clear tube | 145 | FS | -0.1, -8.7, -6.0 | 2.0 | 10.4 | 10.6 | 1.0 | 100.0% | 5/5 |

## Measurement and correspondence

![The marked point in colour and rectified left views, far and near](results/marks.jpg)

The marks are the triangular black speck in front of the green rack, the nearest corner hole at the yellow-rack end, the solid web one row inward, the ribbed crown of the lying flask’s pink cap, a patch inside its broad upper face, the long upper side edge near the base, and the cylindrical end of the upper loose clear microtube beside the taped Petri dish in the far wrist image. The hole reference is the centre **at rim height**. An actual return from inside the opening gives an error for this positioning task even if that depth is physically real.

I used the [previous D405 optical-to-link6 transform](../bench-camera-accuracy/results/handeye.json) unchanged for both methods. Its original fit used ten poses and 589 hole observations, with 1.87 px fitted and 2.32 px held-out radial RMS. I composed it with the measured flange pose for each exposure. Fixed views were for survey and contact review only. No front positions or revised camera transforms entered the comparison.

I selected one colour point per landmark and pose, then used the previous study’s 39 × 39 patch matching with ±8 px search and subpixel refinement on every exposure. The lowest correlation was 0.893. I read native aligned depth, colour, left and right from one stable publication before running the same 32-iteration inference as the hub’s fs_depth. Seven stationary bursts, each with five distinct timestamps, provided 35 stereo pairs and 70 landmark observations per method. Median request time was 0.54 s. A single burst could show multiple landmarks. No pilot frames entered the table.

Both streams were 640 × 480. The colour pinhole (fx, fy, cx, cy) was (391.968, 391.447, 321.167, 237.483) px. Rectified left was (386.180, 386.180, 318.535, 237.257) px with an 18.035 mm baseline. I passed the same marked ray to point_xyz for each 7 × 7 median, converting each coordinate by subtracting the colour principal point, dividing by the colour focal length, multiplying by the left focal length and adding the left principal point. This is the pinhole approximation of the previous fit. Residual distortion and rectification error remain possible.

**The pixel difference matters at 5 mm.** It moved the sampled location by 2.1–5.0 px. Using identical numeric pixel indices instead changed mean FS points by 0.8–3.4 mm (median 1.9 mm). Those results are also in the CSV as `literal`. The clear face still missed by 31.4 and 33.7 mm. No second point was picked to improve a result.

## Fresh contact references and limits

I checked the wrist projection before lowering the empty closed fingers. The native firm-contact settings stayed active. I evaluated tic.tip_of from the logged joints at contact and retained the descent traces. The table below uses level coordinates in mm, with X along robot X, Y along up × X, and height above the arm profile’s table origin. These positions document this run only.

| Reference | X | Y | Height | Evidence |
|---|---:|---:|---:|---|
| Table mark | 129.2 | −895.5 | 2.4 | Second approach, reviewed onset 3.97 s. First probe beside the spot gave 2.2 mm height but missed laterally. |
| Hole | 68.5 | −863.9 | 29.9 | Detected deck contact at 3.77 s, then +½ and −2½ pitches along level X and Y. |
| Web | 62.0 | −844.5 | 29.9 | Same deck touch, one 12.9 mm pitch toward the end. |
| Pink cap | 177.0 | −498.4 | 23.8 | Reviewed at 3.54 s. A small slide was visible after probing. Both bursts preceded contact. |
| Clear face | 149.3 | −536.4 | 24.3 | Reviewed at 3.10 s. A second point on the flat top gave 25.2 mm. |
| Clear edge | 128.2 | −542.9 | 26.0 | Reviewed at 3.00 s. Tip centre 4 mm inside the edge, estimated from the separate pre-touch image at touched height. |
| Clear tube | 270.2 | −656.4 | 11.8 | Reviewed at 2.54 s on the barrel near the mouth. A finger can contact off-centre. |

Only the deck triggered the automatic stall detector. For the other surfaces I selected the slowing and sustained load change in the joint trace with the contact pictures, before the lowest reading under load. These are **provisional contact references**. The edge offset uses the same hand-eye to transfer a short lateral distance and is not wholly independent. At the rack I used the observed orientation of the current grid, almost level-axis aligned, and the nominal pitch. The common deck touch was (62.0, −831.6, 29.9). The colour marks on the featureless face and along the edge used the contact location projected into the image as a correspondence aid, so these results test depth at a known feature and cannot measure autonomous picking accuracy.

The table height differed by 0.2 mm between probes and the two nearby top heights by 0.9 mm. These are local checks, not an absolute accuracy claim. Lateral drift during the probes reached about 13 mm. The tactile midpoint, actual part of the pad in contact, chosen onset, hand-eye error and the visually matched feature can differ by several millimetres. The two ranges used different views. The five frames share a pose, mark and reference. Small differences such as 2 versus 3 mm should not be used to rank cameras. The clear face discrepancy is much larger than these uncertainties.

## Could one correction fix it?

The dominant error depends on the surface. At the far pose the cap was within a millimetre vertically while the clear face was 26.6 mm too low. The tube and the edge were intermediate. The opening sometimes returned a point below the deck. A uniform shift or range scale cannot reconcile those surfaces in the same image.

As a diagnostic, I fit a constant level-frame translation and, separately, a multiplier on depth along each ray. The full-data fits were (+4.1, +2.1, +6.6) mm and 0.9584. Holding out both distances of one landmark at a time, the RMS error of the 14 mean points was **13.8 mm uncorrected, 13.0 mm with translation and 12.7 mm with scaling**. Even the scaled prediction missed the held-out face by 24.8 and 29.2 mm. Neither correction was applied to the reported measurements or the arm.

## End state

The rule required about 5 mm on opaque **and** clear landmarks. Neither range qualified. No closure on an object, lift or return was attempted. The photographed flask remained lying on the table, the loose tube stayed beside the dish and the racks remained upright. Nothing left the table. Arm4 parked at its recorded zero on the stops (worst residual 0.0497 rad). [Fresh side](run/folded/side0.png) and [Orbbec](run/folded/orbbec0.png) views are preserved in the [evidence gallery](results/evidence.html).
