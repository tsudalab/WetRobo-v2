"""Inventory bounded current-bench RGB-D archives without capturing or moving.

Last inspected 2026-10-10. Reads array headers and small metadata only; current
broker files are rotating live state, not an atomic capture made by this audit.
Does not edit hub services, robot state, camera position, or calibration.
"""

import hashlib
import json
from pathlib import Path
import time
import zipfile

import numpy as np


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive_header(path):
    headers = {}
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not name.endswith(".npy"):
                continue
            with archive.open(name) as stream:
                version = np.lib.format.read_magic(stream)
                shape, fortran, dtype = np.lib.format._read_array_header(stream, version)
                headers[name[:-4]] = {"shape": list(shape), "dtype": str(dtype), "object_dtype": bool(dtype.hasobject)}
    values = {}
    with np.load(path, allow_pickle=False) as data:
        for name in ("intrinsics", "depth_scale", "frame_times", "transform", "up"):
            if name in headers and np.prod(headers[name]["shape"], dtype=int) <= 64 and not headers[name]["object_dtype"]:
                values[name] = data[name].tolist()
    return {"path": str(path), "size_bytes": path.stat().st_size, "mtime_unix_s": path.stat().st_mtime,
            "arrays": headers, "small_metadata": values}


def main():
    workspace = Path(__file__).resolve().parents[2]
    hub = Path("/home/user/src/google/wetrobo-hub")
    experiments = workspace
    candidates = list((experiments / "grasp/flask_grasp").glob("mount-measure-*.npz"))
    candidates += list((experiments / "grasp/gripper_geometry").glob("audit-*.npz"))
    candidates += list((hub / "state/analysis/labowner").glob("*path-refused-*.npz"))
    for camera in ("side", "overhead"):
        folders = sorted((experiments / "models/decisions_api/evaluation_data").glob(f"{camera}_*"))
        candidates += [folder / "depth.npz" for folder in folders[-2:]]
    candidates += [experiments / "carry/flask_transfer/depth.npz", experiments / "carry/flask_transfer/after_calibration/depth.npz"]
    archives = [archive_header(path) for path in sorted(set(candidates), key=lambda p: p.stat().st_mtime, reverse=True) if path.exists()]
    cameras = {}
    for name in ("side", "overhead", "head"):
        path = hub / f"state/frames/{name}.json"
        metadata = json.loads(path.read_text())
        cameras[name] = {"path": str(path), "metadata_read_unix_s": time.time(), "metadata": metadata,
                         "full_6dof_pose_saved": any(key in metadata for key in ("camera_pose", "T_world_camera", "quaternion", "translation")),
                         "atomic_rgb_depth_capture_by_this_audit": False}
    calibration = {}
    for name in ("side", "overhead"):
        path = hub / f"registry/calibration/{name}.json"
        if path.exists():
            value = json.loads(path.read_text())
            calibration[name] = {"path": str(path), "sha256": digest(path), "keys": sorted(value),
                                 "created": value.get("created"), "valid_while": value.get("valid_while"),
                                 "status": value.get("status"), "accepted": value.get("accepted"),
                                 "refinement": value.get("cad_image_refinement")}
    metadata_examples = []
    for path in sorted((experiments / "models/decisions_api/evaluation_data").glob("side_*/camera_metadata.json"))[-2:]:
        meta = json.loads(path.read_text())
        metadata_examples.append({"path": str(path), "metadata": meta,
                                  "rgb_exists": path.with_name("rgb.jpg").exists(), "depth_exists": path.with_name("depth.npz").exists()})
    kit = Path("/home/user/src/google/wetrobo-jev/artifacts")
    older_examples = []
    for path in sorted((kit / "jev_door").glob("resume_20260920*/head/capture.json"))[:3]:
        value = json.loads(path.read_text())
        older_examples.append({"path": str(path), "keys": sorted(value), "reason_not_selected": "September incumbent incubator task, not established as the present October stock-gripper flask scene"})
    report = {
        "description": __doc__, "created_unix_s": time.time(), "hardware_actions": False,
        "archives": archives, "current_camera_metadata": cameras, "calibration_records": calibration,
        "saved_metadata_examples": metadata_examples, "older_kit_examples": older_examples,
        "source_findings": [
            {"path": str(hub / "hub/vision.py"), "finding": "snapshot checks frames_published before and after reading RGB/depth. Archives preserve the resulting hub Frame, not independent hardware sensor timestamps. This audit does not prove atomicity during the writer's multi-file replacement window. backproject uses depth pixel centers: RGB u=(column+0.5)*scale_x-0.5 and v=(row+0.5)*scale_y-0.5, then pinhole projection in metres."},
            {"path": str(hub / "hub/camd.py"), "finding": "read_up uses Record3D get_camera_pose quaternion only to compute up_in_camera. Publication does not retain pose translation or full camera-to-world rotation. Intrinsics are read once per session and cached; image/depth/metadata files are individually replaced."},
            {"path": str(experiments / "grasp/flask_grasp/calibrate_mount_run.py"), "finding": "Saved calibration bundles retain each hub Frame RGB/depth pair, frame timestamps, intrinsics and depth scale. Camera stayed fixed while gripper opened/closed; these are repeated single-view observations, not a moved-camera trajectory."},
            {"path": str(experiments / "models/decisions_api/collect.py"), "finding": "RGB and depth come from the same vision.snapshot Frame. camera_metadata.json is read separately afterwards, so its unix_s may differ; intrinsics/pose association must be checked rather than presumed exact."},
            {"path": str(hub / "hub/refusal_video.py"), "finding": "Refusal archives save checked cloud, RGB, camera transform, up and tool/path arrays, with frame timestamp/intrinsics in matching JSON. The cloud is a path-check input, not necessarily the complete unfiltered scene; examine exclusions before scene reconstruction."}
        ],
        "recommended_existing_inputs": [
            {"priority": 1, "path": str(experiments / "grasp/flask_grasp/mount-measure-1791616718904373212.npz"), "use": "Recent October fixed-side-camera full RGB-D bundle, intrinsic/depth-grid scale and timestamps. Reconstruct one selected frame for display; do not merge moving gripper silhouettes naively.", "missing": "No full camera world-pose stream, no synchronized global scene scan, no per-frame gravity in this archive."},
            {"priority": 2, "path": str(hub / "state/analysis/labowner/20261010-164607-path-refused-fcf34640.npz"), "use": "Newer frame RGB, transformed collision cloud and calibration evidence for cross-checking visible scene sections.", "missing": "Full organized depth not preserved; cloud may omit authorized contacts, robot self-depth or range-filtered points."},
            {"priority": 3, "path": str(experiments / "models/decisions_api/evaluation_data/side_019"), "use": "Older October RGB/depth with saved intrinsics/gravity metadata; useful alternate stationary frame after provenance check.", "missing": "Not synchronized against other camera and no moved-camera extrinsics; current object/arm positions can differ."}
        ],
        "multiview_assessment": {
            "ready": False,
            "reason": "No verified current-bench moved-camera sequence with saved 6DoF poses found in the bounded reviewed sources. Two fixed cameras do not automatically constitute aligned views; overhead robot calibration is refused and side-only calibration becomes invalid after camera movement.",
            "what_to_record_next": "For a deliberate camera scan save exact RGB/depth pairs, source timestamps, camera intrinsics, full Record3D pose with session/world identity and tracking validity, gravity, and frame convention. Keep the scene still or identify/mask dynamic robot/object regions; retain capture calibration provenance.",
            "scope": "Moving a camera may improve coverage but does not itself provide accepted robot extrinsics or collision-ready geometry. This audit neither captures nor moves it."
        },
        "limitations": ["Bounded current workspace/hub archive audit, not exhaustive inventory of all lab history", "Image/depth dimensions do not prove depth accuracy on transparent plastic", "Old dual-arm/NYU scene artifacts are not the current stock-gripper robot model", "No SpatialLM inference or 3D reconstruction performed by this audit"]
    }
    output = Path(__file__).with_name("local_rgbd_audit.json")
    output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"output": str(output), "archives": len(archives), "live_camera_names": list(cameras),
                      "archive_shapes": [{"name": Path(a["path"]).name, "arrays": list(a["arrays"]), "small_metadata": a["small_metadata"]} for a in archives[:3]]}))


if __name__ == "__main__":
    main()
