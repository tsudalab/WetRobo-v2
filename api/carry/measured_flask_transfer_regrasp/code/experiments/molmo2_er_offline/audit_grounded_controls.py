"""Independently check grounded-route input controls, last checked 2026-10-10.

Reads original archived RGB, prepared inputs, coarse annotation and actual runner
input assembly. Does not read inference outputs or modify inference/report code.
The annotations remain approximate assistant-inspected 2D regions, not ground truth.
"""

import ast
import hashlib
import json
from pathlib import Path
import re

import numpy as np
from PIL import Image

from infer_saved import load_cases, requests_for_case


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    folder = Path(__file__).resolve().parent
    root = folder.parents[1]
    manifest_path = folder / "grounding_cases.json"
    manifest = json.loads(manifest_path.read_text())
    landmarks = json.loads((folder / "grounding_landmarks.json").read_text())
    labels = {row["case_id"]: row for row in landmarks["cases"]}
    original_questions = None
    for node in ast.parse((folder / "infer_saved.py").read_text()).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "QUESTIONS" for t in node.targets):
            original_questions = ast.literal_eval(node.value)
    base_question = original_questions["route_json"]
    actual_inputs = {case["id"]: case for case in load_cases(manifest_path, False, "explicit_route")}
    rows, failures = [], []

    def check(condition, message):
        if not condition:
            failures.append(message)

    check(len(manifest["cases"]) == 6, "Expected six controlled inputs")
    check(manifest["baseline_question_sha256"] == hashlib.sha256(base_question.encode()).hexdigest(), "Baseline question hash changed")
    check(manifest["landmarks_sha256"] == sha(folder / "grounding_landmarks.json"), "Landmark file hash changed")
    for case in manifest["cases"]:
        label = labels[case["base_case"]]
        entry = case["input"]["images"][0]
        original = root / label["source"]
        prepared = root / entry["path"]
        with Image.open(original) as image:
            rotated = np.asarray(image.convert("RGB").transpose(Image.Transpose.ROTATE_270))
        with Image.open(prepared) as image:
            actual = np.asarray(image.convert("RGB"))
        check(sha(original) == label["source_sha256"], case["id"] + ": original hash mismatch")
        check(sha(prepared) == entry["sha256"], case["id"] + ": prepared hash mismatch")
        check(actual.shape == rotated.shape == (720, 960, 3), case["id"] + ": shape mismatch")
        different = np.any(actual != rotated, axis=2)
        changed = int(different.sum())
        bbox = None
        if changed:
            ys, xs = np.nonzero(different)
            bbox = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        marked = case["condition"] == "coordinates_marked"
        check((changed > 0) == marked, case["id"] + ": unexpected image difference")
        # Only the tight neighborhoods of endpoint rings and A/B text may change.
        allowed = np.zeros((720, 960), dtype=bool)
        for field in ("distal_fingertip_region", "cap_neck_target_region"):
            x, y = label[field]["center_pixel_xy"]
            allowed[max(0,y-30):min(720,y+31),max(0,x-12):min(960,x+60)] = True
        check(not np.any(different & ~allowed), case["id"] + ": changes outside endpoint-label neighborhoods")
        question = case["input"]["question"]
        check(question.endswith(base_question), case["id"] + ": common base question differs")
        check(question.count(base_question) == 1, case["id"] + ": missing or duplicated base question")
        prefix = question[:-len(base_question)]
        supplied = case["condition"] != "image_only"
        check(bool(prefix) == supplied, case["id"] + ": unexpected prefix in baseline")
        check(case["anchors_provided_to_model"] == supplied, case["id"] + ": wrong anchor disclosure")
        for role, symbol, field in (("start","A","distal_fingertip_region"),("target","B","cap_neck_target_region")):
            anchor = case["anchors"][role]
            check(anchor["pixel_xy"] == label[field]["center_pixel_xy"], case["id"] + ": center changed")
            check(anchor["region_xyxy"] == label[field]["region_xyxy"], case["id"] + ": region changed")
            expected_center = [round(value / dim * 1000, 2) for value, dim in zip(anchor["pixel_xy"], [960,720])]
            expected_region = [round(value / dim * 1000, 2) for value, dim in zip(anchor["region_xyxy"], [960,720,960,720])]
            check(anchor["normalized_xy"] == expected_center and anchor["normalized_region_xyxy"] == expected_region, case["id"] + ": normalization mismatch")
            if supplied:
                match = re.search(rf"{symbol} center=(\[[^]]+\]), rough region \[xmin,ymin,xmax,ymax\]=(\[[^]]+\])", prefix)
                check(match is not None, case["id"] + ": anchor text missing")
                if match:
                    check(json.loads(match[1]) == expected_center and json.loads(match[2]) == expected_region, case["id"] + ": anchor text numeric mismatch")
        if supplied:
            check("0-to-1000 full-image scale" in prefix and "approximate image anchors" in prefix, case["id"] + ": missing units/uncertainty qualifier")
        selected = actual_inputs[case["id"]]
        request = requests_for_case(selected, "explicit_route", ["route_json"])
        check(request == [{"task_id": "route_json", "question": question}], case["id"] + ": actual runner question differs")
        check(selected["images"] == [prepared.resolve()], case["id"] + ": actual runner image differs")
        check(not {"anchors","evaluator_only","observed_outcome","history","comparison_source"}.intersection(selected), case["id"] + ": extra fields enter selected model context")
        forbidden = ["0.0014", "33.8", "51.4", "observed_outcome", "evaluator_only", "closed empty", "empty grasp"]
        check(not any(word in question for word in forbidden), case["id"] + ": retrospective outcome fragment found")
        rows.append({"case_id": case["id"], "condition": case["condition"], "changed_pixels_vs_rotated_original": changed,
                     "changed_pixel_bbox_xyxy": bbox, "common_base_question_sha256": hashlib.sha256(base_question.encode()).hexdigest(),
                     "question_sha256": hashlib.sha256(question.encode()).hexdigest(), "image_sha256": sha(prepared)})
    result = {"description": __doc__, "status": "passed" if not failures else "failed", "failures": failures,
              "sources": {name: sha(folder / name) for name in ["grounding_cases.json","grounding_landmarks.json","prepare_grounded_routes.py","infer_saved.py","cluster_grounded.sh"]},
              "cases": rows, "hardware_actions": False,
              "manual_source_review": "prepare_grounded_routes reads only original/upright images, supplied endpoints and regions. Prefix contains endpoint hints only, no intermediate waypoint list or observed future outcome. All six use the same base route question. Inference assembly supplies only selected question and images.",
              "limits": ["Anchors are coarse assistant-inspected 2D estimates, not verified jaw-center truth",
                         "Existing cyan SAM annotation is present in every condition",
                         "Marked variant changes pixels and adds a marker-explanation sentence; its contrast with coordinate-only estimates that combined treatment",
                         "Only two related archived scenes; this audit checks input controls, not generalization or physical validity"]}
    (folder / "grounded_controls_audit.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"status": result["status"], "failures": failures, "changed_pixels": [row["changed_pixels_vs_rotated_original"] for row in rows]}))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
