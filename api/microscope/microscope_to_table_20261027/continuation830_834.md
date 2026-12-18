# Return to microscope, 830–834

Continuation of continuation818_829.md. These are observations from this run, not reusable pose defaults.

- 830 returned the empty hand down 30 mm to the body previously left on the wood. Fresh images showed no apparent displacement before closing.
- 831 regrasped the body at measured 56.4 mm jaw width and carried it to the microscope using the existing measurement-relative transfer API. Close through capture took 9.014618 seconds; release and retreat were NOT included, so this is not a complete ten-second placement. Side calibration was accepted; head was used only for qualitative RGB review. The 20 mm source-cap height was a hypothesis because transparent-object depth could return the background.
- 832 contact seeking stopped on an unclassified joint-2 load increase (0.686 Nm). Measured descent was 3.04 mm. Load alone was not treated as independent support proof; current images showed the body edge at the stage and its footprint inside the stage.
- 833 opened 40 percent of the remaining jaw travel using the newly extended existing release API. Measured opening was 61.1 mm. The tilted body pivoted visibly while settling on the microscope stage. A slipped event was recorded at 1793084512.754; prior grasp image correspondence is invalid. This is a limitation of the stage return, not evidence for a stable timed cycle.
- 834 retreated the empty hand 50 mm upward using the public axis-preserving path. Fresh head, side, and RealSense overview images in retreat834/transfer/move/move/views/snapshot.png show the whole flask remains on the microscope stage, separated from the hand. Measured gripper ratio was 0.8757. Thus tabletop placement and return placement were verified, but complete stable ten-second legs were not.

The full-rotation carry in 823 stalled at joint 6 near -0.92728 rad with a measured 6.0497 Nm peak. The subsequent axis-only path retained measured wrist angle and completed transport but changed world body orientation, contributing to the pivot in 833. Do not replay the stalled path or convert these measurements into new artificial limits. Investigate current-state route/orientation choices with the existing public planner.

Successful tabletop partial opening and independent support in 828–829 were committed as 499f517b and submitted as promotion 20261027-labowner-979416 (pending). The request does not claim ten-second cycles or stable stage release. Relevant local suite: 99 passed; request-time checks: 21 passed.

next834.json ends the existing continuation process without further motion. Do not replay support827 or its continuation chain. The active ten-second-cycle goal remains unfinished.
