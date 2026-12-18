"""Reproduce original A/B wording on new raw and old successful observations.

Last checked 2026-10-11. Only the new-frame endpoint numbers and image differ
for the transfer case; the old positive control retains its original question,
image and anchors verbatim. No intermediate coordinates or route edits.
"""
import copy
import hashlib
import json
from pathlib import Path
from infer_saved import load_cases

ROOT = Path(__file__).resolve().parents[2]
TASK = Path(__file__).resolve().parent


def validate_controls(run_dir, expected_count=2):
    manifest = json.loads((run_dir / "manifest.json").read_text())
    cases = load_cases(run_dir / "manifest.json", False, "explicit_route")
    old = next(case for case in json.loads((TASK / "assumed_route_cases.json").read_text())["cases"]
               if case["base_case"] == "target_after_withdrawal")
    if len(cases) != expected_count:
        raise ValueError(f"Expected {expected_count} exact A/B control cases")
    provenance, images = [], []
    for case, selected in zip(manifest["cases"], cases):
        question = old["input"]["question"]
        for label, name in [("A", "start"), ("B", "target")]:
            question = question.replace(f"{label}={old['anchors'][name]['normalized_xy']}",
                                        f"{label}={case['anchors'][name]['normalized_xy']}")
        if question != case["input"]["question"]:
            raise ValueError("Control question does not exactly preserve original A/B template")
        actual_hash = hashlib.sha256(selected["images"][0].read_bytes()).hexdigest()
        if actual_hash != case["input"]["images"][0]["sha256"]:
            raise ValueError("Control image hash mismatch")
        provenance.append({"case_id": case["id"], "image_sha256": actual_hash,
                           "question_sha256": hashlib.sha256(question.encode()).hexdigest()})
        images.extend(selected["images"])
    return provenance, images


def main():
    original = next(case for case in json.loads((TASK / "assumed_route_cases.json").read_text())["cases"]
                    if case["base_case"] == "target_after_withdrawal")
    fresh = copy.deepcopy(json.loads((ROOT / "experiments/molmo_er_grasp/run01/manifest.json").read_text())["cases"][0])
    fresh["id"] = "current_raw_exact_AB"
    fresh["input"]["images"][0]["path"] = "experiments/molmo_er_grasp/run01/raw_1.png"
    fresh["input"]["experiment_condition"] = "current_raw_exact_AB"
    question = original["input"]["question"]
    for label, name in [("A", "start"), ("B", "target")]:
        question = question.replace(f"{label}={original['anchors'][name]['normalized_xy']}",
                                    f"{label}={fresh['anchors'][name]['normalized_xy']}")
    fresh["input"]["question"] = question
    fresh["image_transform"] = copy.deepcopy(json.loads((ROOT / "experiments/molmo_er_grasp/run01_marked/manifest.json").read_text())["cases"][0]["image_transform"])
    positive = copy.deepcopy(original)
    positive["id"] = "old_success_exact_AB_positive_control"
    positive["input"]["experiment_condition"] = "old_success_exact_AB_positive_control"
    positive["interpretation"] = "Archived positive control only; cannot produce a current robot target"
    folder = ROOT / "experiments/molmo_er_grasp/run01_exact_ab_controls"
    folder.mkdir(exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps({"root_relative_to_manifest": "../../..",
        "hardware_actions": False, "cases": [fresh, positive]}, indent=2) + "\n")
    provenance, _ = validate_controls(folder)
    (folder / "control_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(json.dumps(provenance, indent=2))


if __name__ == "__main__":
    main()
