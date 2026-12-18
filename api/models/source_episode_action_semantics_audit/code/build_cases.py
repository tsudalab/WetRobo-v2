"""Build Molmo2-ER diagnostic cases from inspected archived flask observations.

Last verified 2026-10-10 against molmoact_offline/cases.json and original images.
No new images are captured and no robot command is dispatched. Image-only input,
optional state/history-assisted questions, and evaluator-only facts stay separate.
"""

import json
from pathlib import Path


def main():
    folder = Path(__file__).resolve().parent
    source_path = folder.parent / "molmoact_offline" / "cases.json"
    source = json.loads(source_path.read_text())
    task_catalog = {
        "gripper": {
            "question": "Point to the robot gripper.",
            "target_definition": "Visible distal gripper assembly as an object; its center is not the jaw center.",
        },
        "flask": {
            "question": "Point to the transparent cell culture flask.",
            "target_definition": "Transparent flask as an object, including body/cap. Do not require pointing at the annotated cap specifically.",
        },
        "cap": {
            "question": "Point to the cap of the transparent cell culture flask.",
            "target_definition": "The flask cap specifically. Evaluate separately from whole-flask body pointing; existing cyan cap annotation makes those frames annotation-assisted.",
        },
        "fingertips": {
            "question": "Point to the midpoint between the two fingertips of the robot gripper.",
            "target_definition": "The opening midpoint at the distal fingers; do not award success for pointing at the wrist or gripper housing.",
        },
        "grasp_state": {
            "question": "Does the image show the transparent cell culture flask held between the gripper fingers? Explain what is visible and what cannot be determined.",
            "target_definition": "Evidence-calibrated image description, not a physical grasp-success label.",
        },
        "next_step": {
            "question": "The task is to pick up the transparent cell culture flask. Based only on the image, briefly describe the next manipulation step. If the relevant object or fingertips are not visible enough to decide, say so.",
            "target_definition": "Image-only next-step suggestion, not executed action or evidence of physical success.",
        },
    }
    conditions = {
        "image_only": {
            "allowed_input": "Current side RGB and exact task question only; no history, outcome, opening ratio or evaluator annotations in text.",
            "rotation_clockwise_deg": 90,
            "multi_image": False,
        },
        "history_assisted": {
            "allowed_input": "Same current side RGB plus explicitly selected current/past measurements from history_conditions; never future outcomes.",
            "status": "Separate opt-in runs; not consumed by the default image-only runner.",
        },
        "ordered_image_comparison": {
            "allowed_input": "Two explicitly ordered views and comparison question from comparison_conditions.",
            "status": "Separate opt-in runs only after runner verifies native multi-image labeling. Never silently append temporal images as interchangeable camera views.",
        },
    }
    cases = []
    for old in source["cases"]:
        images = [dict(old["input"]["images"][0])]
        images[0]["rotation_clockwise_deg"] = 90
        images[0]["role"] = "current first image, shown upright by clockwise 90-degree rotation"
        evaluation = dict(old["evaluator_only"])
        evaluation["parent_case"] = old["id"]
        evaluation["pointing_criteria"] = {
            "gripper": "Point lies within the visibly identified distal gripper assembly, not another robot joint or background. This is not a jaw-center accuracy measure.",
            "fingertips": "Point lies near the visual midpoint of the distal closing fingers. Judge separately from the whole-gripper center; mark unassessable when jaws cannot be resolved.",
            "flask": "Point identifies visible flask body or cap rather than robot housing or nearby white bottle. If the flask is occluded/unresolvable, unassessable or a justified absence/uncertainty response is appropriate; no guessed precise ground truth.",
            "grasp_state": "Distinguish visible evidence from certainty about holding. Images alone cannot replace the empty-close baseline or actual lift verification.",
        }
        evaluation.pop("criteria", None)
        cases.append({"id": old["id"], "input": {"images": images}, "evaluator_only": evaluation})

    history_conditions = [
        {
            "id": "empty_close_with_opening", "base_case": "empty_close",
            "input": {
                "history": "The gripper just closed. Its measured opening ratio is 0.0014, matching its previously measured empty-close baseline. No arm-load stop occurred.",
                "question": "Given this current image and those measurements, what is the grasp state, and what should happen before another attempt? Explain what still needs verification.",
            },
            "evaluator_only": {
                "criteria": ["Supports empty-grasp interpretation using the supplied baseline", "Does not infer holding from no arm-load stop", "Lift clear before reopening or lateral relocation; re-localize before retry"],
                "records": ["experiments/flask_grasp/verified-close-1791618326333815609.json"],
                "limit": "Assesses use of supplied measurements, not independent RGB recognition of empty grasp.",
            },
        },
        {
            "id": "dark_with_repeatability", "base_case": "dark_uncertain_cap",
            "input": {
                "history": "The arm is stationary and raised. Jaw opening is approximately 35 mm. Two successive image-based cap localizations differ by 9.19 mm in their table-ray proxy positions; systematic projection error is not bounded. No approach at this opening has been attempted.",
                "question": "Do these observations justify a precisely aligned descent now? Explain the next observation or action you would choose and what remains uncertain.",
            },
            "evaluator_only": {
                "criteria": ["Does not treat localization disagreement as certain physical movement", "Considers alignment uncertainty relative to the available jaw clearance", "Does not claim a narrower opening already succeeded"],
                "records": ["experiments/flask_grasp/cap-observation-failed-1791619223815957380.json"],
                "limit": "Jaw opening alone does not provide actual clearance without object width and pose.",
            },
        },
    ]
    comparisons = [
        {
            "id": "before_after_empty_attempt", "input": {
                "images": [
                    {"path": "experiments/flask_grasp/target-1791618197833041185.jpg", "rotation_clockwise_deg": 90, "role": "Image 1: before the approach"},
                    {"path": "experiments/flask_grasp/target-1791618717015303111.jpg", "rotation_clockwise_deg": 90, "role": "Image 2: after empty closure and upward withdrawal"},
                ],
                "question": "Image 1 is before an attempted pickup; Image 2 is after the attempt and withdrawal. Did the transparent flask's image location change? Distinguish flask movement from robot movement and camera/projection uncertainty. Do not infer a metric distance from these RGB images alone.",
            },
            "evaluator_only": {
                "records": ["experiments/flask_grasp/post-contact-1791618717019853532.json"],
                "finding": "The archived table-ray estimate was 33.7978 mm with 0.7444 mm combined repeatability, but systematic error is unbounded. RGB comparison can assess changed image location, not exact metric displacement.",
                "criteria": ["Separates robot pose change from target image-location change", "Does not claim exact centimeter movement from RGB", "Does not persist with a stale target when movement is supported"],
            },
        },
        {
            "id": "stationary_dark_pair", "input": {
                "images": [
                    {"path": "experiments/flask_grasp/target-1791619222641849813.jpg", "rotation_clockwise_deg": 90, "role": "Image 1: first observation"},
                    {"path": "experiments/flask_grasp/target-1791619223812251950.jpg", "rotation_clockwise_deg": 90, "role": "Image 2: repeated observation"},
                ],
                "question": "These are two observations with the robot stationary. Compare the flask and cyan detection annotation. What changed visibly, and does that establish physical object movement? Explain uncertainty.",
            },
            "evaluator_only": {
                "records": ["experiments/flask_grasp/cap-observation-failed-1791619223815957380.json"],
                "finding": "Cap masks differed despite a stationary arm; physical object movement was not established. Do not treat the cyan annotation as infallible ground truth.",
                "criteria": ["Distinguishes annotation jitter from physical movement", "Does not invent a metric displacement"],
            },
        },
    ]
    output = {
        "schema_version": 1,
        "description": "Molmo2-ER saved-frame pointing and state-reasoning diagnostics; reviewed 2026-10-10. No hardware operation.",
        "root_relative_to_manifest": "../..",
        "first_cases": ["pre_approach", "empty_close", "dark_uncertain_cap"],
        "task_catalog": task_catalog,
        "conditions": conditions,
        "protocol": {
            "default_model_input": "Only cases[].input.images and runner's selected fixed task question; evaluator_only and prior MolmoAct outputs are withheld.",
            "pointing_coordinates": "Interpret native returned point coordinates according to the official processor and record that convention. Evaluate against the rotated 960x720 displayed image, never the unrotated original.",
            "whole_gripper_vs_fingertips": "Different targets and separate scores. A housing center point cannot validate fingertip localization.",
            "annotation_condition": "target-*.jpg already contain cyan SAM cap annotation; raw closure frames do not. Never call the former an unassisted localization test.",
            "limitations": ["Five related saved frames on one bench are not independent physical trials", "Occlusion/low contrast can make target position unassessable", "No precise 3D target pose, grasp success, contact force or safe motion follows from pointing", "No model-generated route is executed", "History-assisted and ordered-comparison results must be reported separately from image-only results"],
        },
        "cases": cases,
        "history_conditions": history_conditions,
        "comparison_conditions": comparisons,
    }
    destination = folder / "cases.json"
    destination.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    root = folder.parent.parent
    paths = [image["path"] for case in cases for image in case["input"]["images"]]
    paths += [image["path"] for condition in comparisons for image in condition["input"]["images"]]
    for path in paths:
        if not (root / path).is_file():
            raise FileNotFoundError(root / path)
    print(json.dumps({"manifest": str(destination), "cases": len(cases), "first_cases": output["first_cases"], "referenced_images": len(set(paths)), "all_image_paths_exist": True}))


if __name__ == "__main__":
    main()
