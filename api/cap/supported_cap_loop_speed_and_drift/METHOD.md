# supported-cap-loop-speed-and-drift

**Status: interrupted**

Faster supported locked-cap cycles with runtime jaw-preserving empty hover, capture-only recovery and evidence-gated in-run batching.

## Setup

fast-loop06: 30-degree ceiling,2-second continuous trajectory,40mm empty lift with5deg compensated hover, fixed measured anchor; all native guards retained.

## Measured results

Latest resume45-loop achieved29.49399993deg wrist with visible bottle following, then real loss of cap grasp at aperture0.0014 while stationary; next review refused changed state before release. resume46 empty retreat completed. Prior fast-loop06 achieved86.781993deg then empty regrasp. Actual new-session resume32 empty recovery and resume44 nonempty branch used import-composed API. Local image-motion collection completed4poses in42.53s but holdout9.467px rejected map. Positive empty90deg/5s stalled atq6=-0.93rad after35.514deg, torque2.89Nm and native tracking stop; matches runtime notes. Negative60deg reached59.601deg.

## Verdict

Whole360 speedup remains incomplete. Do not enable stable batch or resume old grasp after actual loss. Preclose projection can hide fore/aft miss; bottle shifts during alignment as well as turn. Read runtime positive wrist plateau before selecting stroke.

## Earlier results and verdicts

- 2026-10-23 (labowner, results): Three loaded strokes measured86.781993deg. Two complete regrasp cycles worked; third closure measured0.0014 empty ratio and stopped before turn. Depth-only correction also empty. Fresh reviewed side/head cap-center triangulations estimate26.996mm horizontal displacement from initial measurement (ray disagreements4.09 and5.29mm), including intervening failed closures. No same-run stable-cycle batch enabled. New acquisition ongoing.
- 2026-10-23 (labowner, verdict): Fixed-anchor fast execution is not stable yet. Do not treat three pictures with apparently bracketed cap as reliable contact; closed pads showed fore/aft miss and bottle displacement. Preserve actual empty-width refusal, improve centering and axis before claiming endpoint-only speed.

Tried by labowner on 2026-10-23; last updated by labowner 2026-10-23.

## Update notes (from the weekly refresh)

- 2026-10-23 (labowner): what (as this caller put it): Supported locked-cap fast-loop trials with fresh all-camera contact evidence and public continuous wrist motion.
