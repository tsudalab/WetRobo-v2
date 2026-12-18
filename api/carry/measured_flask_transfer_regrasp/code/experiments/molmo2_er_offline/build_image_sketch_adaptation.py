"""Build bounded prompt alternatives on the unchanged run01 marked photograph.

Last checked 2026-10-10. This is a separately named prompt experiment, not a
reproduction of the earlier hypothetical-route question. S/T are the only
supplied coordinates. Metric validation is delegated, not claimed complete.
The source observation and exact coordinate transform remain unchanged.
"""
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    parent = ROOT / "experiments/molmo_er_grasp"
    source = json.loads((parent / "run01_marked/manifest.json").read_text())["cases"][0]
    start = source["anchors"]["start"]["normalized_xy"]
    target = source["anchors"]["target"]["normalized_xy"]
    schema = (
        "Return only a JSON object with exactly status, waypoints, reason. "
        "status is proposed or insufficient_visibility. waypoints is an ordered list of objects "
        "with exactly step (consecutive integer starting at 0), x, y, phase. "
        "Coordinates x and y are normalized 0 to 1000 over this full image, origin top left, "
        "x right and y down. Use phase labels start, approach, grasp, lift. "
        "Use one start, one to three approach points, one grasp, then one illustrative lift point. "
        "If no image-space candidate can be drawn, use insufficient_visibility and an empty list. "
        "reason must say this is an image-space candidate and physical motion remains unverified."
    )
    prompts = [
        (
            "image_sketch_external_metric_validation",
            "This input is a photograph of a robot gripper and a transparent cell culture flask. "
            f"The cyan ring labelled S marks the supplied start fingertip midpoint S={start}; "
            f"the magenta ring labelled T marks the supplied flask cap/neck target T={target}. "
            "Your task is ONLY to draw an ordered image-space candidate from S toward T, with an "
            "illustrative lift after T. Use these supplied markers; do not re-detect their locations. "
            "An external adapter will independently determine metric heights, inverse kinematics, "
            "collision and load constraints before deciding whether any movement can be executed. "
            "Those physical checks have not been completed; you do not need to infer or certify physical "
            "feasibility to provide this image-space candidate. No robot commands will be taken directly "
            "from this drawing. Choose your own intermediate image coordinates. Start exactly at S, "
            "include a grasp point exactly at T, and finish with an illustrative image-space lift. "
            "Do not invent metric distances, robot-frame positions, joint angles or pressure readings. " + schema,
        ),
        (
            "image_annotation_external_metric_validation",
            "Annotate this photograph with an ordered 2D polyline candidate. This is an image annotation "
            "task, not a request to approve or execute robot motion. "
            f"Use the cyan S marker at {start} as the first point and the magenta T marker at {target} "
            "as the grasp point. Between them, choose one to three approach points from the photograph; "
            "after T choose one illustrative lift point. No intermediate points are supplied. "
            "A separate adapter will evaluate metric heights, IK, collisions and measured loads; "
            "do not assess these unknown physical quantities in this annotation task. " + schema,
        ),
    ]
    folder = parent / "run01_sketch_adaptation"
    folder.mkdir(exist_ok=True)
    for index, (condition, question) in enumerate(prompts):
        case = copy.deepcopy(source)
        case["id"] = condition
        case["input"]["experiment_condition"] = condition
        case["input"]["question"] = question
        case["input"]["images"][0]["path"] = "experiments/molmo_er_grasp/run01_marked/input.png"
        case["interpretation"] = "Prompt adaptation on the same marked run01 observation; external metric validation is required, not asserted complete"
        manifest = {"root_relative_to_manifest": "../../..", "hardware_actions": False,
                    "conditional_execution": "primary" if index == 0 else "only if primary validly returns insufficient_visibility",
                    "cases": [case]}
        (folder / ("manifest.json" if index == 0 else "fallback_manifest.json")).write_text(json.dumps(manifest, indent=2) + "\n")
    print(folder)


if __name__ == "__main__":
    main()
