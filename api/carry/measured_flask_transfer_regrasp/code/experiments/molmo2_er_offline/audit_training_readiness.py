"""Inspect archived demonstration timing, video pairing and action provenance.

Last checked 2026-10-10. Reads all 45 existing HDF5s and matching video metadata;
extracts representative existing video frames for visual inspection. Does not
start a model, train, contact hardware, or infer missing action labels.
"""

import json
from pathlib import Path
import subprocess

import h5py
import numpy as np


def scalar(value):
    if hasattr(value, "tolist"):
        return value.tolist()
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return value


def main():
    folder = Path(__file__).resolve().parent
    root = folder.parents[1]
    rows = []
    examples = []
    seen = set()
    for path in sorted((root / "demo").rglob("*.hdf5")):
        video = path.with_name(path.stem + "_head.mp4")
        with h5py.File(path, "r") as data:
            timestamps = np.asarray(data["timestamps"], dtype=float)
            rgb_times = np.asarray(data["rgb_frame_timestamps"], dtype=float)
            pos = np.asarray(data["right_ee_pos"], dtype=float)
            quat = np.asarray(data["right_ee_quat"], dtype=float)
            attrs = {key: scalar(value) for key, value in data.attrs.items()}
            keys = list(data.keys())
            grip = np.unique(data["right_gripper"][()]).tolist()
        row = {"episode": str(path.relative_to(root)), "keys": keys, "attributes": attrs,
               "samples": len(timestamps), "pose_timestamp_start": float(timestamps[0]),
               "duration_seconds": float(timestamps[-1]-timestamps[0]),
               "pose_step_seconds_min_median_max": np.quantile(np.diff(timestamps),[0,.5,1]).tolist(),
               "nonincreasing_pose_timestamps": int(np.sum(np.diff(timestamps)<=0)),
               "rgb_timestamp_duplicates": int(len(rgb_times)-len(np.unique(rgb_times))),
               "rgb_minus_pose_seconds_min_median_max": np.quantile(rgb_times-timestamps,[0,.5,1]).tolist(),
               "right_position_min_max_m": [pos.min(axis=0).tolist(), pos.max(axis=0).tolist()],
               "right_max_adjacent_position_change_m": float(np.linalg.norm(np.diff(pos,axis=0),axis=1).max()),
               "right_quaternion_norm_min_max": [float(np.linalg.norm(quat,axis=1).min()),float(np.linalg.norm(quat,axis=1).max())],
               "right_gripper_values": grip, "video": str(video.relative_to(root)), "video_exists": video.exists()}
        if video.exists():
            result = subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_entries",
                                     "stream=width,height,nb_frames,r_frame_rate,avg_frame_rate,duration", "-of","json",str(video)],check=True,capture_output=True,text=True)
            row["video_stream"] = json.loads(result.stdout)["streams"][0]
            row["video_frames_equal_pose_samples"] = int(row["video_stream"].get("nb_frames", -1)) == len(timestamps)
        rows.append(row)
        if path.parent.name not in seen and video.exists():
            seen.add(path.parent.name)
            import cv2
            capture = cv2.VideoCapture(str(video))
            for label, index in (("start",0),("middle",len(timestamps)//2),("end",len(timestamps)-1)):
                capture.set(cv2.CAP_PROP_POS_FRAMES,index)
                ok, frame = capture.read()
                if ok:
                    image_path = folder / "legacy-demo-frames" / f"{path.parent.name}-{label}.png"
                    image_path.parent.mkdir(exist_ok=True)
                    cv2.imwrite(str(image_path), frame)
                    examples.append({"episode": row["episode"], "video_frame_index": index,
                                     "image": str(image_path.relative_to(root)), "video": row["video"]})
            capture.release()
    output = {"description": __doc__, "hardware_actions": False, "episodes": rows, "visual_examples": examples,
              "summary": {"episode_count": len(rows), "videos_present": sum(r["video_exists"] for r in rows),
                          "video_frame_count_matches": sum(r.get("video_frames_equal_pose_samples",False) for r in rows),
                          "episodes_with_rgb_timestamp_duplicates": sum(r["rgb_timestamp_duplicates"]>0 for r in rows),
                          "max_abs_rgb_pose_timestamp_difference_seconds": max(max(abs(v) for v in r["rgb_minus_pose_seconds_min_median_max"]) for r in rows),
                          "tasks": sorted(seen)},
              "interpretation": "One video frame per pose index and matching timestamps support pairing only. They do not prove camera exposure synchronization, action-command provenance, unchanged embodiment or successful manipulation.",
              "current_source_provenance": [
                  {"path":"demo/README.md", "finding":"15 teleoperated demonstrations each for bottle cap, petri lid and incubator door. HDF5 end-effector positions/orientations; separate downscaled head previews; original depth not included."},
                  {"path":"rollout/controller.py:get_observation", "finding":"Current recorder receives measured RPC poses, processed binary gripper state and latest camera frames, not desired command actions. Current code may postdate July recordings, so this is source evidence consistent with channel naming, not exact historical writer certification."},
                  {"path":"rollout/recorder.py:_recording_worker", "finding":"Current implementation appends measured poses and camera timestamp for each written preview frame, without intended target/action queue labels."},
                  {"path":"replay_demo.py:frame_to_action", "finding":"Replay reinterprets recorded poses as absolute end-effector targets. That is not evidence the dataset recorded intended policy actions."}
              ]}
    path = folder / "training_readiness_inventory.json"
    path.write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({"output":str(path),"summary":output["summary"],"visual_examples":examples}))


if __name__ == "__main__":
    main()
