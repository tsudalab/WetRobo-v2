"""Archive official MolmoAct2 interface sources for a read-only Piper audit.

Last checked 2026-10-10. Downloads code/config/model cards only, never weights;
does not import model code, allocate a GPU or connect to a robot.
"""
import json
from pathlib import Path
from urllib.request import urlopen

DESTINATION = Path(__file__).resolve().parent / "action_interface_sources"


def main():
    DESTINATION.mkdir(exist_ok=True)
    for name in ["MolmoAct2", "MolmoAct2-Think", "MolmoAct2-DROID", "MolmoAct2-LIBERO"]:
        with urlopen(f"https://huggingface.co/api/models/allenai/{name}") as response:
            metadata = json.load(response)
        revision = "d8c1abd8a27d8e859455bbe514df2bcc617db0fb" if name.endswith("-DROID") else metadata["sha"]
        target = DESTINATION / name
        target.mkdir(exist_ok=True)
        (target / "source.json").write_text(json.dumps({"repository": "allenai/" + name, "revision": revision}, indent=2))
        for filename in ["README.md", "norm_stats.json", "config.json", "modeling_molmoact2.py"]:
            with urlopen(f"https://huggingface.co/allenai/{name}/resolve/{revision}/{filename}") as response:
                (target / filename).write_bytes(response.read())
        stats = json.loads((target / "norm_stats.json").read_text())
        print(json.dumps({"model": name, "revision": revision, "embodiments": {
            tag: {key: value.get(key) for key in ["setup_type", "control_mode", "action_horizon", "camera_keys"]}
            for tag, value in stats["metadata_by_tag"].items()}}, indent=2))


if __name__ == "__main__":
    main()
