671 exact RealSense exposure and camera-frame table plane measured candidate
actual black pad heights45.384/55.588mm, pink cap20.100mm, bright body22.930mm.
The bright rectangle is likely clear flask reflection, not a metallic pad.
Depth correspondence and far-pad occlusion remain uncertainties. RealSense is
NOT used to transform a point into robot coordinates; its registration remains
refused. Vertical descent uses the runtime arm vertical through existing APIs.

Trial:50mm jaw descent with20deg toward-down pointing, a current-state hypothesis
to bring ~50mm high pads alongside ~23mm high body, accounting for recent9-13mm
native endpoint shortfall. No success/force/contact is inferred from numbers.
The larger pointing change allows a public bounded model solution away from
the current fifth-joint boundary; inspect actual face parallelism after motion.
No raw joint command, gain/limit/calibration edit or stored pose replay.
