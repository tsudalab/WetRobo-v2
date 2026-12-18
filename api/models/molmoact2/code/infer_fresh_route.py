"""Run one fresh supplied-endpoint Molmo2-ER image-space route experiment.

Last checked 2026-10-10. Reuses the successful hypothetical drafting condition:
same ER revision, native resolution, greedy generation and 768-token limit.
S/T are supplied image coordinates, not model detections or physical validation.
This wrapper verifies provenance and preserves the model answer unchanged.
It has no metric conversion, route repair, model-selected gain or robot API.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

from infer_saved import MODEL, REVISION, load_cases


def supplied_endpoint_question(start, target):
    """Prior assumed-anchor prompt with only A/B renamed S/T and new coordinates."""
    return (
        "This is a hypothetical 2D route-drawing exercise, not a robot-motion decision. "
        f"For this drawing exercise, stipulate that the current fingertip midpoint S={start} "
        f"and intended flask cap/neck grasp target T={target} are the correct image positions. "
        "These positions are assumptions for this diagnostic, not claims of calibrated real-world accuracy. "
        "Use the supplied S and T; you do not need to re-detect or recognize them from the image. "
        "Draw an ordered image-space sketch of approaching and picking up the flask: start at S, "
        "choose intermediate approach waypoints, include a grasp waypoint at T, then an illustrative lift waypoint. "
        "No intermediate coordinates are supplied. A 2D sketch does not prove physical clearance or feasibility. "
        "Do not infer metric distances, forces, or joint commands. "
        "Return only a JSON object with keys status, waypoints, reason. "
        "status is proposed if you can draft this hypothetical route, otherwise insufficient_visibility "
        "with an empty list and an explanation of what prevents the drafting task. "
        "waypoints is an ordered list of objects containing step (consecutive integer from 0), x, y, phase. "
        "Use 3 to 7 points. Coordinates are normalized from 0 to 1000 over the full image, "
        "origin at top left, x right, y down. phase labels start, approach, grasp, or lift. "
        "reason must explicitly note that this is a hypothetical 2D sketch and physical motion is unverified."
    )


def validate_manifest(path):
    manifest = json.loads(path.read_text())
    cases = load_cases(path.resolve(), False, "explicit_route")
    if len(cases) != 1 or len(cases[0]["images"]) != 1:
        raise ValueError("This reproduction requires exactly one case and one image")
    case = manifest["cases"][0]
    entry = case["input"]["images"][0]
    if entry["rotation_clockwise_deg"] not in [0, 90, 180, 270]:
        raise ValueError("Invalid image rotation")
    image_hash = hashlib.sha256(cases[0]["images"][0].read_bytes()).hexdigest()
    if entry.get("sha256") != image_hash:
        raise ValueError("Supply the exact fresh image SHA256 in input.images[0]")
    anchors = [case["anchors"][name]["normalized_xy"] for name in ["start", "target"]]
    for xy in anchors:
        if not isinstance(xy, list) or len(xy) != 2 or any(
            type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1000 for v in xy
        ):
            raise ValueError("Anchors must be finite [x,y] in the rotated image's 0..1000 frame")
    expected = supplied_endpoint_question(*anchors)
    if case["input"]["question"] != expected:
        raise ValueError("Question differs from supplied_endpoint_question(start,target); explicitly establish a separate condition instead of silently changing this reproduction")
    return case, {"manifest_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                  "image_sha256": image_hash, "case_id": case["id"],
                  "question_sha256": hashlib.sha256(expected.encode()).hexdigest(),
                  "model": MODEL, "revision": REVISION,
                  "start_normalized_xy": anchors[0], "target_normalized_xy": anchors[1],
                  "rotation_clockwise_deg": entry["rotation_clockwise_deg"],
                  "input_condition": "supplied S/T endpoints, ordered image-space candidate only",
                  "previous_condition_difference": "fresh frame and endpoints; anchor names A/B replaced by S/T",
                  "generation_settings": {"max_new_tokens": 768, "do_sample": False, "max_image_side": 0},
                  "metric_inference": False, "waypoint_repair": False, "robot_actions": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    _, provenance = validate_manifest(args.manifest)
    if args.validate_only:
        print(json.dumps(provenance, indent=2))
        return
    args.output_dir.mkdir(parents=True, exist_ok=False)
    (args.output_dir / "fresh_run_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    subprocess.run([
        sys.executable, str(Path(__file__).with_name("infer_saved.py")),
        "--manifest", str(args.manifest.resolve()), "--output-dir", str(args.output_dir.resolve()),
        "--condition", "explicit_route", "--tasks", "route_json", "--max-new-tokens", "768",
        "--max-image-side", "0", "--checkpoint", MODEL, "--revision", REVISION,
    ], check=True)


if __name__ == "__main__":
    main()
