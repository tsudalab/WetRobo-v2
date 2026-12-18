"""Summarize run01 input comparisons and the archived positive control.

Last checked 2026-10-11. Reads preserved results; never adds/changes model
waypoints or copies an old route onto the current scene. Counts are prompt
conditions from one captured observation, not independent physical trials.
"""
import hashlib
import json
from pathlib import Path
import sys

FOLDER = Path(__file__).resolve().parent
ER = FOLDER.parent / "molmo2_er_offline"
sys.path.insert(0, str(ER))
from render_routes import parse_answer


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    rows = []
    for result_path in sorted(FOLDER.glob("run01*/results/*/route_json/result.json")):
        result = json.loads(result_path.read_text())
        generated = result_path.with_name("generated.txt")
        answer = parse_answer(generated.read_text(), result["generation_limit_reached"])
        rows.append({"case_id": result["case_id"], "condition": result["route_experiment_condition"],
                     "result_path": str(result_path.relative_to(FOLDER)), "result_sha256": digest(result_path),
                     "generated_sha256": digest(generated), "status": answer["status"],
                     "waypoint_count": len(answer["waypoints"]), "reason": answer["reason"],
                     "generation_seconds": result["generation_seconds"],
                     "input_image_sha256": result["input_images"][0]["sha256"],
                     "old_observation_control": result["case_id"] == "old_success_exact_AB_positive_control"})
    current = [row for row in rows if not row["old_observation_control"]]
    positive = next(row for row in rows if row["old_observation_control"])
    previous = ER / "results-assumed/target_after_withdrawal__coordinates_assumed/route_json/generated.txt"
    summary = {
        "updated_on": "2026-10-11", "selected_method": "Measured supplied endpoints -> Molmo2-ER ordered 2D candidate -> independently checked metric adapter",
        "current_source_observation": "run01", "current_prompt_conditions": len(current),
        "current_abstentions": sum(row["status"] == "insufficient_visibility" for row in current),
        "current_proposed_routes": sum(row["status"] == "proposed" for row in current),
        "old_positive_control_reproduced_byte_identically": positive["generated_sha256"] == digest(previous),
        "results": rows,
        "infrastructure_failure": "Job 41760 failed before generation because a parser helper was absent; fixed and retried as 41761. It is not counted as a model abstention.",
        "input_transport_check": "41762 result records contain nonempty pixel_values [7,729,588], image_token_pooling [955,4] and image start/end tokens supplied to model.generate.",
        "conclusions": [f"All {len(current)} current-observation conditions abstained; no current model route exists to execute.",
                        "The original A/B wording also abstained on the current image, while the archived positive control reproduced exactly.",
                        "This rules out S/T renaming alone and supports that the inference pipeline remains functional; image and endpoint geometry differences remain confounded.",
                        "The preserved method remains selected; a new reachable viewpoint or measurement may be evaluated as a separate observation."],
        "limits": [f"{len(current)} input/prompt conditions on one observation, not independent scenes or physical trials",
                   "The older proposed route is an image-space positive control, not a current or verified physical trajectory",
                   "Inference jobs execute no robot commands; hub initialization or separate motion must be reported separately"],
        "model_route_executed": False, "old_route_copied_to_current_scene": False,
    }
    destination = FOLDER / "current_route_summary.json"
    destination.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"summary": str(destination), "current_conditions": len(current),
                      "current_abstentions": summary["current_abstentions"],
                      "old_positive_byte_identical": summary["old_positive_control_reproduced_byte_identically"]}))


if __name__ == "__main__":
    main()
