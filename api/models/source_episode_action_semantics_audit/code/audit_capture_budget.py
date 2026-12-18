"""Compute a diagnostic lateral grasp budget from archived measurements only.

Last checked: 2026-10-10. No robot imports, live observations, control edits or
execution. Opening is a measured RPC ratio converted through the stock-tool
model, not a direct caliper measurement. Cap diameter is a non-guaranteed product
drawing dimension. Missing orientation, pad overlap and systematic uncertainty
remain unknown; this script never emits a usable control threshold.
"""

import argparse
import ast
import hashlib
import json
from pathlib import Path


PRODUCT_DRAWING = "https://aimg.as-1.co.jp/c/2/8589/04/02858901draw.pdf?v=dd78dcf079458edc335facbc17eac390d9c094c5"
CAP_DIAMETER_DRAWING_MM = 23.1


def literal_assignment(path, name):
    """Read a simple numeric source assignment without importing its module."""
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            value = ast.literal_eval(node.value)
            if not isinstance(value, (int, float)):
                raise ValueError(f"{name} is not a numeric literal")
            return float(value)
    raise ValueError(f"No literal assignment for {name} in {path}")


def main():
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opening-record", type=Path, default=root / "experiments/flask_grasp/open-1791619142940285148.json")
    parser.add_argument("--observation-record", type=Path, default=root / "experiments/flask_grasp/cap-observation-failed-1791619223815957380.json")
    parser.add_argument("--geometry-source", type=Path, default=Path("/home/user/src/google/wetrobo-hub/hub/clearance.py"))
    parser.add_argument("--tracker-source", type=Path, default=root / "experiments/flask_grasp/target_motion.py")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("capture_budget_audit.json"))
    args = parser.parse_args()
    opening = json.loads(args.opening_record.read_text())
    observation = json.loads(args.observation_record.read_text())
    ratio = float(opening["open"]["measured"])
    if not 0 <= ratio <= 1 or abs(ratio - float(opening["after"]["gripper_ratio"])) > 1e-6:
        raise ValueError("Opening record is inconsistent")
    per_finger_m = literal_assignment(args.geometry_source, "FINGER_TRAVEL_M")
    provisional_threshold_m = literal_assignment(args.tracker_source, "THRESHOLD_M")
    model_gap_mm = ratio * 2 * per_finger_m * 1000
    nominal_half_gap_mm = (model_gap_mm - CAP_DIAMETER_DRAWING_MM) / 2
    stationary_spread_mm = float(observation["spread_m"]) * 1000
    files = [args.opening_record, args.observation_record, args.geometry_source, args.tracker_source]
    result = {
        "description": __doc__, "status": "offline_diagnostic_only", "hardware_actions": False,
        "sources": [{"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in files],
        "measured": {
            "opening_ratio_rpc": ratio,
            "ratio_source": "opening record open.measured, agrees with after.gripper_ratio",
            "stationary_table_ray_spread_mm": stationary_spread_mm,
            "observation_ok": observation["ok"],
            "spread_interpretation": "Maximum displacement from the mean of two stationary same-feature table-ray observations. Not true target motion, calibrated uncertainty or a grasp-success measure."
        },
        "model_and_product_inputs": {
            "stock_finger_travel_m": per_finger_m,
            "finger_travel_type": "Nominal stock-tool geometry read from source; no hardware import",
            "nominal_cap_diameter_mm": CAP_DIAMETER_DRAWING_MM,
            "cap_diameter_type": "Official product drawing, page 1, VTC-F25V; dimensions explicitly not guaranteed",
            "product_drawing": PRODUCT_DRAWING,
            "product_identification": "Operator identified AS ONE VIOLAMO vented 25 cm2 culture flask; no instance dimension measured"
        },
        "derived_illustration": {
            "opening_gap_from_ratio_and_model_mm": model_gap_mm,
            "formula": "(RPC ratio * 2 * nominal per-finger travel - nominal cap diameter) / 2",
            "nominal_symmetric_lateral_half_gap_mm": nominal_half_gap_mm,
            "assumptions": "Cap presents its drawing diameter along jaw closing axis and is centered in the modeled gap. Actual cap orientation, contact section and shoulder clearance are not verified.",
            "existing_provisional_threshold_mm": provisional_threshold_m * 1000,
            "threshold_exceeds_nominal_half_gap_by_mm": provisional_threshold_m * 1000 - nominal_half_gap_mm,
            "stationary_spread_fraction_of_nominal_half_gap": stationary_spread_mm / nominal_half_gap_mm,
            "meaning": "The existing 10 mm displacement criterion exceeds this illustrative lateral half-gap even before subtracting other errors. Two-frame scatter consumes much of the illustrative half-gap, but is not a calibrated probability or complete error bound."
        },
        "unknown": {
            "actual_width_along_closing_axis_mm": None,
            "finger_pad_overlap_margin_mm": None,
            "approach_axis_inclusion_margin_mm": None,
            "grasp_centering_error_at_narrow_opening_mm": None,
            "cap_orientation": None,
            "instance_cap_diameter_tolerance_mm": None,
            "opening_geometry_error_mm": None,
            "calibration_error_bound_mm": None,
            "segmentation_systematic_error_bound_mm": None,
            "height_parallax_error_bound_mm": None,
            "execution_error_bound_mm": None
        },
        "control_conclusion": {
            "new_threshold_m": None,
            "complete_capture_region": None,
            "close_ready": "not_established",
            "reason": "Missing physical dimensions and systematic error bounds prevent a certified positive capture margin. No narrow-opening approach was executed in these archived records. Do not replace 10 mm with the nominal half-gap as a hard-coded threshold.",
            "next_use": "Use this calculation to choose which uncertainties and geometric dimensions to measure. Keep runtime grasp decisions unchanged until the complete region and error budget are justified."
        }
    }
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"output": str(args.output), "gap_mm": model_gap_mm,
                      "nominal_half_gap_mm": nominal_half_gap_mm,
                      "old_threshold_mm": provisional_threshold_m * 1000,
                      "new_threshold_m": None, "close_ready": "not_established"}))


if __name__ == "__main__":
    main()
