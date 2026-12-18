"""Aggregate saved GPU diagnostics without interpreting points as correct.

Last checked 2026-10-10. Counts verified result records and finite timings;
manual audits remain separate and are not physical grasp-success scores.
No robot clients, image manipulation or network calls.
"""
import hashlib
import json
from pathlib import Path
import statistics


def main():
    root = Path(__file__).resolve().parent
    groups = {}
    for folder, expected in (("results", 20), ("results-history", 2),
                             ("results-comparison", 2), ("results-cap", 5), ("results-route", 5),
                             ("results-grounded", 6), ("results-assumed", 2)):
        files = sorted((root / folder).glob("*/*/result.json"))
        rows = [json.loads(path.read_text()) for path in files]
        if len(rows) != expected or any(row["robot_actions_executed"] for row in rows):
            raise ValueError(f"Missing or unexpected hardware results: {folder}")
        seconds = [row["generation_seconds"] for row in rows]
        groups[folder] = {
            "questions": len(rows),
            "points_returned_questions": sum(bool(row["pointing"]["points"]) for row in rows),
            "pointing_accuracy": "See manual audits; a returned point is not a correct detection",
            "generation_seconds": {"min": min(seconds), "median": statistics.median(seconds), "max": max(seconds)},
            "latency_scope": "GPU-synchronized generate call; varies with generated text length; excludes preprocessing/loading",
            "peak_allocated_gib": max(row["peak_cuda_allocated_bytes"] for row in rows) / 2**30,
            "generation_limit_reached_count": sum(row["generation_limit_reached"] for row in rows),
            "record_sha256": {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest() for path in files},
        }
    droid = json.loads((root / "droid_smoke/result.json").read_text())
    if droid["status"] != "completed" or droid["hardware_actions"]:
        raise ValueError("DROID smoke did not complete offline")
    summary = {
        "description": __doc__, "robot_actions_executed": False,
        "er": groups,
        "droid": {key: droid[key] for key in ("repo_id", "expected_revision", "latency_seconds", "peak_allocated_gib", "peak_reserved_gib", "input_source", "piper_performance_evaluated", "task_success_evaluated")},
        "manual_audits": ["audit_results.json", "audit_conditions.json", "audit_cap.json"],
        "grounded_route_controls": "grounded_controls_audit.json",
        "hypothetical_route_constraint_audit": "assumed_route_audit.json",
        "ordered_route_followup": "route_findings.json",
        "conclusions": [
            "MolmoAct2-DROID generated finite 15-step Franka action chunks from the official archived sample; no Piper task performance was measured.",
            "ER gave coarse whole-gripper locations but did not reliably identify precise fingertips, transparent flask parts, or observation uncertainty on these frames.",
            "A 9.19 mm observation disagreement was incorrectly described as improved localization in the history-assisted response.",
            "An explicit ordered route prompt on the same five frames returned insufficient_visibility and no waypoints in all five cases; previous ER images were point visualizations only.",
            "Coarse coordinates and visual anchor markers on two frames still returned no route (six conditions). Stipulating endpoints for hypothetical drafting produced two routes; one grasp missed the supplied target region by about 41 pixels, while the other reached it. This does not validate physical route planning.",
            "Use inert pixel proposals for subsequent independent verification; do not dispatch model text or unverified points as motion.",
            "The illustrative 6.05 mm lateral half-gap is smaller than the current 10 mm target-update criterion, but missing orientation and systematic errors prevent setting a verified replacement threshold."
        ],
        "limitations": ["Five related images on one bench, not independent physical trials", "Three baseline images contain existing cyan SAM annotations", "Different model tasks and image sizes prevent a controlled v1/v2 performance comparison", "No grasp was attempted in this experiment"]
    }
    (root / "experiment_summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"questions": sum(group["questions"] for group in groups.values()), "groups": {name: {key: group[key] for key in ("questions", "generation_seconds", "peak_allocated_gib")} for name, group in groups.items()}, "droid": summary["droid"]}, indent=2))


if __name__ == "__main__":
    main()
