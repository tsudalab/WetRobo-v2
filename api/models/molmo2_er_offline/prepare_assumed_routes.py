"""Build a separately labelled assumed-anchor 2D drafting diagnostic.

Last checked 2026-10-10. Changes the interpretation of supplied anchors to
stipulations for a hypothetical sketch, not verified physical measurements.
No intermediate path coordinates, 3D geometry, force or robot action is supplied.
This tests prompt/task dependence after all six grounding conditions abstained.
"""
import copy
import json
from pathlib import Path
import tarfile


def main():
    folder = Path(__file__).resolve().parent
    root = folder.parent.parent
    source = json.loads((folder / "grounding_cases.json").read_text())
    cases = []
    for original in source["cases"]:
        if original["condition"] != "coordinates":
            continue
        case = copy.deepcopy(original)
        case["id"] = case["base_case"] + "__coordinates_assumed"
        case["condition"] = "coordinates_assumed"
        case["input"]["experiment_condition"] = "coordinates_assumed"
        a, b = case["anchors"]["start"]["normalized_xy"], case["anchors"]["target"]["normalized_xy"]
        case["input"]["question"] = (
            "This is a hypothetical 2D route-drawing exercise, not a robot-motion decision. "
            f"For this drawing exercise, stipulate that the current fingertip midpoint A={a} "
            f"and intended flask cap/neck grasp target B={b} are the correct image positions. "
            "These positions are assumptions for this diagnostic, not claims of calibrated real-world accuracy. "
            "Use the supplied A and B; you do not need to re-detect or recognize them from the image. "
            "Draw an ordered image-space sketch of approaching and picking up the flask: start at A, "
            "choose intermediate approach waypoints, include a grasp waypoint at B, then an illustrative lift waypoint. "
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
        case["interpretation"] = "Assumed endpoints for drawing only; no independent localization or physical route validation"
        cases.append(case)
    manifest = {"description": __doc__, "root_relative_to_manifest": "../..", "cases": cases, "hardware_actions": False}
    output = folder / "assumed_route_cases.json"
    output.write_text(json.dumps(manifest, indent=2) + "\n")
    with tarfile.open(folder / "assumed-inputs.tar.gz", "w:gz") as bundle:
        for path in [output, folder / "cluster_assumed.sh"]:
            bundle.add(path, arcname=str(path.relative_to(root)))
    print(json.dumps({"cases": len(cases), "manifest": str(output), "hypothetical_only": True}))


if __name__ == "__main__":
    main()
