# Current-width supported release

`release_reviewed_support.py` now accepts `--open-remaining-fraction`,
`--duration-s` and `--settle-s`. `TopGrasp.release_support` and the existing
`grasp_from_above.py release-support` command forward the same named arguments.
The default fraction is 1, preserving full opening. A fraction of 0.4 opens
40% of the travel remaining from the aperture measured immediately before
opening. The calculation is imported from `move_reviewed`, not copied.

Use the existing current-image support review and native contact receipt.
Neither a load event nor this aperture command proves support. Review the
post-opening images and verify the object remains when the empty hand retreats.
Pixels, widths, poses and run directories below are evidence, not defaults.

Physical trial828 on 2026-10-27 requested a 0.4 fraction with a 0.4s command
ramp and 0.4s settling. The measured opening changed from 56.4mm to 61.2mm;
the requested normalized aperture was 0.88426. Release through final capture
took 3.844s. Trial829 then raised the empty hand 30mm: fresh head/side images
show the same flask independently on the wood, with the cap/body staying put.
This verifies one partial release, not a repeatability or ten-second-cycle claim.

Evidence:
- `experiments/microscope_to_table_20261027/support827/release/report.json`
- `experiments/microscope_to_table_20261027/retreat829/transfer/move/move/report.json`
- [after opening](http://100.64.0.1:8090/analysis/labowner/snapshot-1793083503068288357.png)
- [after empty retreat](http://100.64.0.1:8090/analysis/labowner/snapshot-1793083615332316263.png)

The preceding transfer used separate approach, verification, carry and support
calls and exceeded ten seconds. Full-rotation carry823 stopped at the previously
observed positive wrist stall; axis-only carry824 retained the flask and reached
the table. Support825/827 returned unclassified load events, preserved unchanged.
An earlier release826 was declined at image review, before opening. Do not
relabel those native results as contact certification or successful timed legs.
