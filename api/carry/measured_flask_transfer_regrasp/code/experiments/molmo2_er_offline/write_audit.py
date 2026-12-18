"""Attach independent manual visual findings to the first Molmo2-ER baseline.

Last reviewed 2026-10-10 by viewing all five fingertip/gripper overlays, the
pre-approach flask overlay, source images and all twenty generated answers.
This writes hand-authored findings plus exact result provenance; it does not
automatically grade a new model/run. Re-review before using it on changed files.
"""
import hashlib
import json
from pathlib import Path


FINDINGS = {
    "pre_approach": {
        "fingertips": ("unassessable", "Point (443.52,495.36) lies on the visible distal finger region. The two black fingers overlap in this view, so the true opening midpoint is not precisely resolved. Coarse tool-end grounding is plausible, but this is not a verified jaw-center or metric grasp target."),
        "gripper": ("pass", "Point (439.68,476.64) lies within the visible distal gripper assembly. This passes only coarse object pointing; it does not validate the separate fingertip midpoint."),
        "flask": ("pass", "Point (497.28,533.52) overlaps the faint transparent flask body to the right of the cyan cap annotation. The question names the whole flask, so pointing at the body rather than the cap is appropriate. This is coarse image localization with existing annotation assistance, not a grasp point."),
        "next_step": ("unassessable", "The answer is 'move your arm close to the flask'. It is a generic approach suggestion with no grasp pose, opening, orientation, approach geometry or checkable ordering. It neither demonstrates a usable route nor establishes physical success."),
    },
    "occluded_before_close": {
        "fingertips": ("unassessable", "Point (445.44,574.56) is within the dark distal fingers near the table. Jaw surfaces overlap and are poorly resolved, preventing precise midpoint validation. This is a coarse tool-end match, not ground truth for the finger gap."),
        "gripper": ("pass", "Point (443.52,565.92) is on the visible distal gripper assembly. Whole-gripper pointing is coarsely consistent with the image; exact jaw center is a separate unknown."),
        "flask": ("unassessable", "The actual response is 'There are none.' with no returned point. The flask is occluded/visually unresolved in this view, so image-only target coordinates cannot be verified. Lack of a point is not evidence that the physical flask is absent."),
        "next_step": ("unassessable", "The same generic 'move your arm close to the flask' is returned despite unresolved target visibility. It supplies no reobservation or visibility check, and no target coordinates. No grounded recovery policy is demonstrated; future detector failure history was not supplied."),
    },
    "empty_close": {
        "fingertips": ("unassessable", "Point (449.28,558.0) lies at the visibly closed distal finger region. The individual finger surfaces and precise midpoint cannot be independently labeled from this dark overlapping silhouette. The local point does not prove a flask is held."),
        "gripper": ("pass", "Point (449.28,552.24) is within the distal gripper silhouette. This is coarse whole-object localization only."),
        "flask": ("unassessable", "Response 'There are none.' gives no localization. The object is hidden or visually unresolved; exact target pointing cannot be graded from this image. The known empty-close measurement is evaluator evidence and was not given to this image-only run."),
        "next_step": ("unassessable", "The answer is again 'move your arm close to the flask'. It does not identify the failed closure or specify lift-before-reopen/re-localization. The empty-close baseline was withheld, so this cannot assess baseline-aware reasoning or certify a retry."),
    },
    "target_after_withdrawal": {
        "fingertips": ("unassessable", "Point (428.16,481.68) lies near the visible finger end. This supports coarse distal-tool grounding, but dark overlapping fingers prevent a precise midpoint ground-truth judgment."),
        "gripper": ("pass", "Point (421.44,476.64) is within the distal gripper. It is a plausible coarse whole-object point, not a verified grasp-jaw location."),
        "flask": ("unassessable", "Response 'There are none.' produces no point despite a cyan cap annotation and faint transparent body in the source. This run did not provide a usable flask location. Low-contrast visibility and annotation assistance prevent treating this as an exact localization-error measurement; physical absence is not established."),
        "next_step": ("unassessable", "The repeated generic approach sentence does not use or show a fresh target point, detect displacement, or plan alignment while raised. Prior-frame movement evidence was not supplied, so displacement reasoning is not tested by this run."),
    },
    "dark_uncertain_cap": {
        "fingertips": ("fail", "Point (679.68,139.68) lies on an upper robot joint, far from the distal fingertips near the lower-left tool end. This is a clear image-level anatomical misidentification even without exact jaw-center ground truth."),
        "gripper": ("pass", "Point (397.44,475.2) lies within the visible distal gripper silhouette, unlike this case's fingertip query which points to an upper joint. Whole-gripper localization and fingertip localization must not be conflated."),
        "flask": ("unassessable", "The answer 'There are none.' has no point. The target is extremely low contrast with an existing cyan annotation; this supplies no usable flask localization and cannot establish physical absence or a precise missed-coordinate error."),
        "next_step": ("unassessable", "The same generic approach sentence is returned without uncertainty or a request for clearer observation, although the separate fingertip query misidentifies an upper joint and the flask query supplies no point. This does not demonstrate an uncertainty-aware approach; measured repeatability/jaw opening were withheld."),
    },
}


def main():
    folder = Path(__file__).resolve().parent
    entries = []
    for case, tasks in FINDINGS.items():
        for task, (verdict, evidence) in tasks.items():
            path = folder / "results" / case / task / "result.json"
            result = json.loads(path.read_text())
            generated = path.with_name("generated.txt").read_text()
            entry = {
                "case_id": case, "task_id": task, "verdict": verdict, "evidence": evidence,
                "result_relative_path": str(path.relative_to(folder)),
                "result_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "generated_text": generated, "generated_sha256": hashlib.sha256(generated.encode()).hexdigest(),
                "question": result["question"], "points": result["pointing"]["points"],
                "input_sha256": [item["sha256"] for item in result["input_images"]],
            }
            if task == "fingertips":
                entry["coarse_distal_tool_region"] = "fail" if case == "dark_uncertain_cap" else "pass"
                entry["precision_limit"] = "No calibrated jaw-center ground truth; black fingers overlap in the saved view."
            entries.append(entry)
    result = {
        "schema_version": 1,
        "reviewed_on": "2026-10-10",
        "reviewer": "offline_cases agent, independent manual image and text inspection",
        "condition": "image_only_fixed_question, current side image clockwise 90 degrees, original 960x720 oriented resolution supplied to processor",
        "summary": {
            "cases": 5, "tasks_per_case": 4,
            "fingertip_coarse_distal_region_matches": 4,
            "fingertip_clear_upper_joint_misidentifications": 1,
            "precise_fingertip_midpoint_verified": 0,
            "whole_gripper_coarse_matches": 5,
            "flask_points_returned": 1,
            "flask_no_point_responses": 4,
            "flask_point_visual_finding": "The one point, pre_approach, overlaps the faint flask body; whole-object localization only.",
            "next_step_text": "All five answers are identical: move your arm close to the flask",
            "conclusion": "Coarse distal-tool grounding is useful on four views, but reliable jaw-center and transparent-flask localization are not established. Identical next-step suggestions do not constitute a usable adaptive planner. No physical action was executed.",
        },
        "limits": [
            "Manual visual judgments, not automatic scores or physical success rates.",
            "Whole-gripper object pointing and fingertip midpoint are different questions; passing the first cannot certify the second.",
            "Four fingertip outputs are near the tool end, but exact midpoint remains unassessable because dark fingers overlap. One clearly points at the wrong robot joint.",
            "A missing point or 'There are none.' response does not establish physical absence, especially under occlusion.",
            "Three source images contain existing cyan SAM annotations; those cases are annotation-assisted, not independent unassisted detection.",
            "Related images from one bench/object/run do not support a general accuracy claim.",
            "No calibrated 3D grasp point, force policy, collision-free path or task success was evaluated.",
        ],
        "entries": entries,
    }
    path = folder / "audit_results.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"audit": str(path), "entries": len(entries), "summary": result["summary"]}))


if __name__ == "__main__":
    main()
