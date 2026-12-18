"""Audit preserved ER answers against their supplied image endpoints.

Last checked 2026-10-12. Uses the documented 0..1000 image convention and
recorded upright dimensions. Reports errors without choosing a grasp tolerance,
repairing points, interpreting image displacement as physical height, or motion.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

from build_exact_ab_controls import validate_controls
from render_routes import parse_answer


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    folder = args.run_dir.resolve()
    manifest = json.loads((folder / "manifest.json").read_text())
    validate_controls(folder, expected_count=len(manifest["cases"]))
    rows = []
    for case in manifest["cases"]:
        result_path = folder / "results" / case["id"] / "route_json/result.json"
        text_path = result_path.with_name("generated.txt")
        result = json.loads(result_path.read_text())
        entry = case["input"]["images"][0]
        if result["case_id"] != case["id"] or result["input_images"][0]["sha256"] != entry["sha256"]:
            raise ValueError("Result case/image differs from manifest")
        if result["question"] != case["input"]["question"]:
            raise ValueError("Result question differs from manifest")
        answer = parse_answer(text_path.read_text(), result["generation_limit_reached"])
        width, height = case["image_transform"]["original_upright_size_wh"]
        target = case["anchors"]["target"]["normalized_xy"]
        start = case["anchors"]["start"]["normalized_xy"]
        def error(point, anchor):
            delta = [point["x"] - anchor[0], point["y"] - anchor[1]]
            pixels = [delta[0] * width / 1000, delta[1] * height / 1000]
            return {"delta_normalized_xy": delta, "delta_pixels_xy": pixels,
                    "distance_pixels": math.hypot(*pixels)}
        row = {"case_id": case["id"], "answer": answer,
               "result_sha256": digest(result_path), "generated_sha256": digest(text_path),
               "input_image_sha256": entry["sha256"], "upright_size_wh": [width, height],
               "supplied_start_normalized_xy": start, "supplied_target_normalized_xy": target,
               "generation_seconds": result["generation_seconds"],
               "grasp_endpoint_errors": [{"step": p["step"], **error(p, target)}
                                         for p in answer["waypoints"] if p["phase"] == "grasp"],
               "evaluator_only": case.get("evaluator_only", {})}
        if answer["waypoints"]:
            row["first_point_start_error"] = error(answer["waypoints"][0], start)
        rows.append(row)
    record = {"reviewed_at_utc": datetime.now(timezone.utc).isoformat(), "cases": rows,
              "model_route_executed": False, "waypoint_repair": False,
              "interpretation": "Endpoint errors are in the model input image, not physical distances. An image-space route is not a validated physical trajectory."}
    job_path = folder / "er_cluster_job.json"
    if job_path.exists():
        job = json.loads(job_path.read_text())
        record["job_id"] = job["job_id"]
        record["not_in_slurm_queue_at_collection"] = job.get("not_in_slurm_queue_at_collection", False)
    destination = folder / "endpoint_audit.json"
    destination.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
