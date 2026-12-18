# reviewed-deep-cap-bottle-righting

**Status: in_use**

Deep opposing cap grasp for fallen-bottle recovery, public aperture-monitored carry, two-view body-axis/gravity review, supported release. Entry: skills/right-bottle-from-reviewed-cap/SKILL.md; Arm.attached_payload and review_body_vertical.py.

## Measured results

2026-10-22 recovery09: grip0.6414; retained carry645 aperture samples with zero width change, although body rotated internally. Upright image errors side0.694deg/head3.622deg, spatial hypothesis4.228deg. Signed-load contact at0.456mm descent, joint2delta+0.526Nm. Opened0.9786; empty50mm jaw retreat and parked arm; fresh three-view image confirms bottle standing. 15 regression tests passed. No360deg cap rotation claimed.

## Verdict

Successful visually supervised recovery, not clean autonomous replay. Deep opposing contact improved retention. Aperture does not detect internal rotation. Contact load plus direct base/table images used because supported tag reference unavailable. Native guards unchanged.

Tried by labowner on 2026-10-22; last updated by labowner 2026-10-22.
Code in `code/` (from `/home/user/src/google/wetrobo-hub/workspaces/labowner/work/skills/right-bottle-from-reviewed-cap`).

## Upstream

- http://100.64.0.1:8090/analysis/labowner/snapshot-1792635847424664162.png

## Update notes (from the weekly refresh)

- 2026-10-22 (review, from a session): (reviewed-deep-cap-bottle-righting) tried: Images verified the bottle standing independently after release and parking. Gripper stop ratio was 0.6414 versus 0.0014 empty; 645 monitoring samples showed unchanged width despite internal bottle rotation. Final opening was 0.9786. Useful when deep opposing cap-wall contact is visible; re-estimate the payload envelope after observed slip and verify support independently before release.
- 2026-10-23 (review, from a session): (reviewed-deep-cap-bottle-righting) interrupted: An initial closure stopped at 54.4% opening and a lift visibly separated the bottle from the table, but the bottle slipped during inward transport. Subsequent positive and reverse wrist adjustments encountered limited response or drift stops; a changed approach finally placed the cap deeper between opposing fingers, with closure and upright placement still unverified. Use the revised orientation and deep-contact review as a recovery candidate; this record does not establish successful righting or reliable cap retention.
- 2026-10-23 (review, from a session): (reviewed-deep-cap-bottle-righting) tried: Photographs confirmed an approximately 36 mm initial lift with approximately 45 mm grasp width. Final projected uprightness errors were approximately 0.7° and 3.6°; the bottle remained standing after release and gripper withdrawal. Related tests: 15 passed. Useful for recovering a tipped bottle when the cap can be held deeply; remeasure body pose during carrying and verify independent support after release.
- 2026-10-30 (review): No newer release or successor model was identified; the supplied snapshot URL now returns an HTML gallery, but local repository commit b0050a67 (2026-10-24) introduces a breaking behavioral change: aperture-change stops and multiple motion guards became warnings that allow motion to continue. The historical supervised-recovery verdict remains, but 'native guards unchanged' no longer describes the current implementation, so guarded replay must be reassessed.
- 2026-11-06 (review): The supplied snapshot URL currently returns an empty WetRobo analysis page, with no model card, repository, paper, or release history to verify changes since 2026-10-22. No newer version, successor, or breaking change could be verified; the verdict remains unchanged, but 'no change' cannot be confirmed.
- 2026-11-24 (review): On 2026-11-24, the supplied snapshot URL returned HTTP 200 with an empty WetRobo gallery HTML page instead of the PNG, preventing verification of the recorded evidence or subsequent changes ([snapshot endpoint](http://100.64.0.1:8090/analysis/labowner/snapshot-1792635847424664162.png)). No version or successor can be established from this link; the supervised-recovery verdict remains provisional on the original observations, which this endpoint no longer supplies.
- 2026-12-01 (review): On 2026-12-01 the supplied snapshot URL returned HTTP 200 with an empty WetRobo analysis HTML index instead of the PNG, so the cited visual evidence is currently unavailable. No release history or successor can be determined from that endpoint; the supervised-recovery verdict is not contradicted, but its supporting image cannot be rechecked.
- 2026-12-08 (review): On 2026-12-08, the supplied snapshot URL returned HTTP 200 with an HTML gallery of current observations rather than the named PNG, making the historical evidence link unusable as supplied; the date of this behavior change is unknown. No versioned release or successor can be established from this link, and nothing retrieved changes the supervised-recovery verdict.
