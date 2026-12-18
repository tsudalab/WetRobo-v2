"""Measure image-space compliance with stipulated endpoints, 2026-10-10.

These distances compare a model sketch to supplied coarse annotations. They
are not measured robot errors or independent localization accuracy. No arm,
metric conversion, collision checking, route correction or new points.
"""
import hashlib
import json
import math
from pathlib import Path
from PIL import Image
from render_routes import parse_answer


def main():
    folder = Path(__file__).resolve().parent
    manifest = json.loads((folder / "assumed_route_cases.json").read_text())
    root = (folder / manifest["root_relative_to_manifest"]).resolve()
    findings = []
    for case in manifest["cases"]:
        directory = folder / "results-assumed" / case["id"] / "route_json"
        result_path = directory / "result.json"
        result = json.loads(result_path.read_text())
        image_path = root / case["input"]["images"][0]["path"]
        if hashlib.sha256(image_path.read_bytes()).hexdigest() != result["input_images"][0]["sha256"]:
            raise ValueError("Input frame mismatch")
        answer = parse_answer((directory / "generated.txt").read_text(), result["generation_limit_reached"])
        if answer["status"] != "proposed":
            raise ValueError("No proposed sketch to audit")
        width, height = Image.open(image_path).size
        points = [{**point, "pixel_xy": [point["x"] * width / 1000, point["y"] * height / 1000]} for point in answer["waypoints"]]
        start = case["anchors"]["start"]["pixel_xy"]
        target = case["anchors"]["target"]["pixel_xy"]
        row = {"case_id": case["id"], "result_sha256": hashlib.sha256(result_path.read_bytes()).hexdigest(),
               "supplied_start_pixel_xy": start, "supplied_target_pixel_xy": target,
               "model_waypoints": points, "start_residual_pixels": math.dist(points[0]["pixel_xy"], start),
               "generation_seconds": result["generation_seconds"],
               "grasp_checks": [], "lift_deltas_from_grasp_pixels": []}
        grasps = [p for p in points if p["phase"].lower() == "grasp"]
        if len(grasps) != 1:
            raise ValueError("Expected one explicitly labelled grasp for this diagnostic")
        grasp = grasps[0]
        x, y = grasp["pixel_xy"]
        x0, y0, x1, y1 = case["anchors"]["target"]["region_xyxy"]
        row["grasp_checks"].append({"step": grasp["step"], "target_residual_pixels": math.dist(grasp["pixel_xy"], target),
                                    "inside_supplied_coarse_target_region": x0 <= x <= x1 and y0 <= y <= y1})
        for point in points:
            if point["phase"].lower() == "lift" and point["step"] > grasp["step"]:
                row["lift_deltas_from_grasp_pixels"].append({"step": point["step"],
                    "dx": point["pixel_xy"][0]-x, "dy": point["pixel_xy"][1]-y,
                    "interpretation": "Image axes only: positive y is down in the displayed image; not calibrated physical up/down."})
        findings.append(row)
    report = {"description": __doc__, "findings": findings, "hardware_actions": False,
              "limits": "Inputs are stipulated coarse 2D endpoints, not ground truth; no metric or physical success claim.",
              "conclusion": "Both hypothetical prompts produced routes. One grasp misses the supplied target region; the other reaches it in 2D. Neither establishes executable 3D planning. Initial six non-stipulated conditions produced no route."}
    (folder / "assumed_route_audit.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
