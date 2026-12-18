"""Validate saved offline case references, not model performance.

Last verified on 2026-10-10 against this workspace's archived flask images.
This has no robot/network imports and never dispatches motion.
"""

import json
from pathlib import Path

from PIL import Image


def main():
    manifest = Path(__file__).with_name("cases.json")
    data = json.loads(manifest.read_text())
    root = (manifest.parent / data["root_relative_to_manifest"]).resolve()
    seen = set()
    images = set()
    for case in data["cases"]:
        if case["id"] in seen:
            raise ValueError(f"Duplicate case: {case['id']}")
        seen.add(case["id"])
        assert case["input"]["instruction"]
        assert case["evaluator_only"]["criteria"]
        for item in case["input"]["images"] + case["evaluator_only"].get("comparison_images", []):
            path = (root / item["path"]).resolve()
            path.relative_to(root)
            with Image.open(path) as image:
                image.verify()
            images.add(item["path"])
        for item in case["evaluator_only"]["records"]:
            path = (root / item).resolve()
            path.relative_to(root)
            if not path.is_file():
                raise FileNotFoundError(path)
    print(json.dumps({"cases": len(seen), "unique_images": len(images),
                      "references_valid": True, "model_inference_run": False}))


if __name__ == "__main__":
    main()
