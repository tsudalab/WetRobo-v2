"""Summarize archived official state/action scales without loading a model.

Last checked 2026-10-10. Statistics describe source embodiments, not Piper units
or an authorization to convert and dispatch generated actions.
"""
import json
from pathlib import Path


def main():
    root = Path(__file__).resolve().parent / "action_interface_sources"
    result = {}
    for path in sorted(root.glob("*/norm_stats.json")):
        tags = json.loads(path.read_text())["metadata_by_tag"]
        result[path.parent.name] = {}
        for tag, metadata in tags.items():
            result[path.parent.name][tag] = {
                "action_key": metadata.get("action_key"),
                "control_mode": metadata.get("control_mode"),
                "normalize_gripper": metadata.get("normalize_gripper"),
                "action_horizon": metadata.get("action_horizon"),
                **{kind: {key: metadata.get(kind, {}).get(key) for key in ["min", "max", "q01", "q99"]}
                   for kind in ["state_stats", "action_stats"]},
            }
    target = root / "interface_scales.json"
    target.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["MolmoAct2"]["franka_molmoact"], indent=2))


if __name__ == "__main__":
    main()
