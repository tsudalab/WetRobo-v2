"""Compare MolmoAct2 source state and delta actions on one archived episode.

Last checked 2026-10-10. HTTP range reads access selected Parquet columns
and row groups intersecting episode zero. This release has one 43 MB row group,
so reading the columns also transfers other episodes before filtering to zero.
Source revision, byte counts, extracted
episode and numerical residuals are retained. No model or robot APIs are used.
Residual agreement identifies algebraic conventions, not physical TCP/frame
definitions or the meaning of unobserved gripper opening.
"""
import hashlib
import io
import itertools
import json
from pathlib import Path
import warnings
from urllib.request import Request, urlopen

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.spatial.transform import Rotation

ROOT = Path(__file__).resolve().parent / "action_interface_sources"
DATASET = "allenai/MolmoAct2-MolmoAct-Dataset-Tabletop"
COLUMNS = ["observation.state", "action.abs_ee_action", "action.del_ee_action",
           "timestamp", "frame_index", "episode_index", "index"]


class RangeReader(io.RawIOBase):
    """Seekable, archived HTTP byte ranges; refuse accidental full-file fetches."""
    def __init__(self, url, size):
        self.url, self.size, self.position = url, size, 0
        self.ranges = []
        self.cache = ROOT / "episode_range_cache"
        self.cache.mkdir(exist_ok=True)

    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.position

    def seek(self, offset, whence=0):
        self.position = offset + (0 if whence == 0 else self.position if whence == 1 else self.size)
        return self.position

    def read(self, size=-1):
        end = self.size if size < 0 else min(self.position + size, self.size)
        start = self.position
        if end <= start:
            return b""
        path = self.cache / f"{start}-{end}.bin"
        if not path.exists():
            request = Request(self.url, headers={"Range": f"bytes={start}-{end-1}"})
            with urlopen(request, timeout=60) as response:
                if response.status != 206:
                    raise RuntimeError("Server did not honor byte-range request")
                payload = response.read()
            if len(payload) != end - start:
                raise RuntimeError("Incomplete byte range")
            path.write_bytes(payload)
        data = path.read_bytes()
        self.ranges.append({"start": start, "end_exclusive": end, "bytes": len(data)})
        self.position = end
        return data


def residual(prediction, actual):
    delta = np.asarray(prediction) - actual
    return {"rmse": float(np.sqrt(np.mean(delta**2))),
            "max_abs": float(np.max(np.abs(delta))),
            "median_l2": float(np.median(np.linalg.norm(delta, axis=-1))),
            "components": int(delta.size)}


def main():
    ROOT.mkdir(exist_ok=True)
    source_path = ROOT / "tabletop_episode_source.json"
    if source_path.exists():
        source = json.loads(source_path.read_text())
    else:
        with urlopen(f"https://huggingface.co/api/datasets/{DATASET}") as response:
            revision = json.load(response)["sha"]
        with urlopen(f"https://huggingface.co/api/datasets/{DATASET}/tree/{revision}/data/chunk-000") as response:
            files = json.load(response)
        item = next(item for item in files if item["path"].endswith("file-000.parquet"))
        source = {"dataset": DATASET, "revision": revision, "file": item["path"], "size": item["size"],
                  "lfs_sha256": item["lfs"]["oid"]}
        source_path.write_text(json.dumps(source, indent=2) + "\n")
    url = f"https://huggingface.co/datasets/{DATASET}/resolve/{source['revision']}/{source['file']}"
    reader = RangeReader(url, source["size"])
    parquet = pq.ParquetFile(reader)
    tables = []
    groups = []
    for group in range(parquet.num_row_groups):
        episode_col = parquet.read_row_group(group, columns=["episode_index"])["episode_index"].to_numpy()
        if np.any(episode_col == 0):
            table = parquet.read_row_group(group, columns=COLUMNS)
            tables.append(table.filter(pa.array(episode_col == 0)))
            groups.append(group)
        if np.any(episode_col > 0):
            break
    episode = pa.concat_tables(tables).sort_by("frame_index")
    destination = ROOT / "tabletop_episode_000.parquet"
    pq.write_table(episode, destination)
    values = episode.to_pydict()
    state = np.asarray(values["observation.state"], dtype=np.float64)
    absolute = np.asarray(values["action.abs_ee_action"], dtype=np.float64)
    actions = np.asarray(values["action.del_ee_action"], dtype=np.float64)
    times = np.asarray(values["timestamp"])
    actual = actions[:-1]
    dpos = state[1:, :3] - state[:-1, :3]
    drot = (state[1:, 3:6] - state[:-1, 3:6] + np.pi) % (2 * np.pi) - np.pi
    scores = {"absolute_action_vs_current_state": residual(absolute, state),
              "forward_fixed_coordinate_translation": residual(dpos, actual[:, :3]),
              "backward_fixed_coordinate_translation": residual(dpos, actions[1:, :3]),
              "forward_translation_velocity": residual(dpos / np.diff(times)[:, None], actual[:, :3]),
              "forward_wrapped_component_rotation_difference": residual(drot, actual[:, 3:6]),
              "forward_unwrapped_component_rotation_difference": residual(np.diff(state[:, 3:6], axis=0), actual[:, 3:6])}
    alternatives = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for seq in ["".join(p) for p in itertools.permutations("xyz")]:
            for convention in [seq, seq.upper()]:
                rotation = Rotation.from_euler(convention, state[:, 3:6])
                local = rotation[:-1].inv().apply(dpos)
                alternatives[convention] = {
                    "translation_in_current_tool_frame": residual(local, actual[:, :3]),
                    "relative_rotation_local_euler": residual((rotation[:-1].inv() * rotation[1:]).as_euler(convention), actual[:, 3:6]),
                    "relative_rotation_global_euler": residual((rotation[1:] * rotation[:-1].inv()).as_euler(convention), actual[:, 3:6])}
        rotation = Rotation.from_rotvec(state[:, 3:6])
        alternatives["rotvec"] = {
            "translation_in_current_tool_frame": residual(rotation[:-1].inv().apply(dpos), actual[:, :3]),
            "relative_rotation_local_rotvec": residual((rotation[:-1].inv() * rotation[1:]).as_rotvec(), actual[:, 3:6]),
            "relative_rotation_global_rotvec": residual((rotation[1:] * rotation[:-1].inv()).as_rotvec(), actual[:, 3:6])}
    grip = {}
    for offset, label in [(0, "current"), (1, "next")]:
        observations = state[offset:len(state)-1+offset, 6]
        for threshold in [0.1, 0.5, 0.9]:
            for inverted in [False, True]:
                prediction = (observations > threshold).astype(float)
                if inverted:
                    prediction = 1 - prediction
                grip[f"{label}_threshold_{threshold}_inverted_{inverted}"] = residual(prediction[:, None], actual[:, 6:7])
    result = {"source": source, "source_url": url,
              "episode": 0, "frames": len(state), "compared_transitions": len(actual),
              "timestamp_interval_min_max": [float(np.diff(times).min()), float(np.diff(times).max())],
              "selected_parquet_row_groups": groups, "total_parquet_row_groups": parquet.num_row_groups,
              "range_reads": reader.ranges, "bytes_read": sum(row["bytes"] for row in reader.ranges),
              "extracted_episode_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
              "state_component_min": state.min(0).tolist(), "state_component_max": state.max(0).tolist(),
              "translation_total_excursion": np.ptp(state[:, :3], axis=0).tolist(),
              "residuals": scores, "alternative_rotation_conventions": alternatives,
              "gripper_threshold_residuals": grip,
              "gripper_action_unique": np.unique(actions[:, 6]).tolist(),
              "interpretation": {
                  "translation": "Episode zero exactly matches forward differences of the source state XYZ; it is not velocity or local-tool displacement under the tested pose interpretations.",
                  "rotation": "Delta rotation matches forward component differences to float32 numerical error, but no independent orientation measurements identify Euler sequence or physical orientation semantics.",
                  "gripper": "All episode-zero gripper actions are zero; no open/close transition permits polarity identification.",
                  "length_units": "The equality identifies common state/action units, not their metric meaning. Multiplying both state and action by the same scale preserves these residual comparisons."},
              "limitations": ["The source file has one row group: approximately 43.1 MB were read despite filtering analysis and extracted data to episode zero",
                              "One episode, not a complete source-dataset contract",
                              "Matching same-coordinate differences does not identify physical frame axes, origin or TCP",
                              "Componentwise angle differences cannot determine Euler order without independent orientation measurements",
                              "Numeric arrays alone cannot prove metric length units or open/closed polarity",
                              "TCP offsets cancel for translation only when orientation is held constant",
                              "No measured Piper state was supplied or any robot action executed"]}
    (ROOT / "tabletop_episode_residuals.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: result[key] for key in ["frames", "bytes_read", "selected_parquet_row_groups", "residuals", "gripper_action_unique"]}, indent=2))


if __name__ == "__main__":
    main()
