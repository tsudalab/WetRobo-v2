"""Run a primary image-sketch prompt and one conditional annotation fallback.

Last checked 2026-10-10. No route edits, extra candidate attempts or robot APIs.
Fallback executes only after a valid insufficient_visibility primary answer.
Each generation remains pinned ER greedy/native-resolution/768 tokens.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from infer_saved import MODEL, REVISION, load_cases
from render_routes import parse_answer


def validate_inputs(run_dir):
    provenance = []
    paths = []
    expected = ["image_sketch_external_metric_validation", "image_annotation_external_metric_validation"]
    for filename, condition in zip(["manifest.json", "fallback_manifest.json"], expected):
        path = run_dir / filename
        data = json.loads(path.read_text())
        cases = load_cases(path, False, "explicit_route")
        if len(cases) != 1 or len(cases[0]["images"]) != 1:
            raise ValueError("Expected exactly one image/case for each prompt")
        case = data["cases"][0]
        if case["input"]["experiment_condition"] != condition:
            raise ValueError("Unexpected adapted prompt condition")
        image_path = cases[0]["images"][0]
        actual_hash = hashlib.sha256(image_path.read_bytes()).hexdigest()
        if case["input"]["images"][0]["sha256"] != actual_hash:
            raise ValueError("Image content differs from manifest")
        provenance.append({"manifest": filename, "manifest_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                           "image_sha256": actual_hash, "case_id": case["id"], "condition": condition,
                           "question_sha256": hashlib.sha256(case["input"]["question"].encode()).hexdigest()})
        paths.append(image_path)
    if provenance[0]["image_sha256"] != provenance[1]["image_sha256"]:
        raise ValueError("Both prompts must use exactly the same marked observation")
    return provenance, paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    provenance, _ = validate_inputs(args.run_dir.resolve())
    if args.validate_only:
        print(json.dumps(provenance, indent=2))
        return
    args.output_dir.mkdir(parents=True, exist_ok=False)
    report = {"input_provenance": provenance, "executed_conditions": [], "fallback_executed": False,
              "model": MODEL, "revision": REVISION, "robot_actions": False, "route_repair": False}
    for index, item in enumerate(provenance):
        manifest = args.run_dir / item["manifest"]
        subprocess.run([sys.executable, str(Path(__file__).with_name("infer_saved.py")),
                        "--manifest", str(manifest.resolve()), "--output-dir", str(args.output_dir.resolve()),
                        "--condition", "explicit_route", "--tasks", "route_json",
                        "--max-new-tokens", "768", "--max-image-side", "0", "--checkpoint", MODEL,
                        "--revision", REVISION], check=True)
        destination = args.output_dir / item["case_id"] / "route_json"
        result = json.loads((destination / "result.json").read_text())
        answer = parse_answer((destination / "generated.txt").read_text(), result["generation_limit_reached"])
        report["executed_conditions"].append({"condition": item["condition"], "status": answer["status"],
                                               "generation_seconds": result["generation_seconds"],
                                               "waypoint_count": len(answer["waypoints"])})
        report["fallback_executed"] = bool(index)
        (args.output_dir / "adaptation_run.json").write_text(json.dumps(report, indent=2) + "\n")
        if answer["status"] != "insufficient_visibility":
            break


if __name__ == "__main__":
    main()
