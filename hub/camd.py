"""Camera broker: one process owns each camera, everyone else reads its output.

A Record3D device can only be held by one process, which is why a live view and an
agent's capture used to knock each other out. Here `camd` is the only holder: it
publishes the newest JPEG, the matching depth array and a small metadata file for
each camera, and every consumer — the monitor page, a task program, a coding agent
— reads those files instead of opening the device.

    python3 hub/camd.py --camera overhead --fps 5
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from io import BytesIO

# A broker's numpy work is small and frequent. OpenBLAS's default pool (one thread per core) spun in the kernel between
# calls: the orbbec broker's depth registration alone kept 11 threads busy, 3.5 of the PC's 12 cores, on the evening
# a stall of the PC hung three CAN adapters (firstbench, 2026-12-11). One thread does the same work in a fifth of the CPU.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import numpy as np  # noqa: E402 - after the thread count, which OpenBLAS reads when it loads
from PIL import Image  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import registry  # noqa: E402

FRAMES = ROOT / "state" / "frames"
RECONNECT_AFTER_S = 30.0
_ROTATION_CACHE: dict = {"mtime": None, "by_name": {}}


def live_rotation(name: str, default: int = 0) -> int:
    """The display rotation site/registry/devices.json gives this camera now, so turning a camera
    upright in the registry shows at once, without restarting its broker (2026-11-24)."""
    path = ROOT / "site" / "registry" / "devices.json"
    try:
        mtime = path.stat().st_mtime
        if mtime != _ROTATION_CACHE["mtime"]:
            cams = json.loads(path.read_text())["cameras"]
            _ROTATION_CACHE.update(mtime=mtime, by_name={c["name"]: int(c.get("rotate_cw_deg", 0))
                                                         for c in cams.values()})
    except (OSError, ValueError, KeyError):
        return default
    return _ROTATION_CACHE["by_name"].get(name, default)


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique per process: a supervisor restart can briefly leave two brokers for
    # one camera, and a shared temp name makes them delete each other's file.
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def read_intrinsics(session, rgb_shape, depth_shape) -> dict | None:
    """Pinhole intrinsics for the RGB image, and how depth pixels map onto it.

    Record3D reports fx, fy, cx, cy for the RGB resolution. The depth array is
    smaller on the LiDAR camera, so a depth pixel (u, v) corresponds to RGB pixel
    (u * scale_x, v * scale_y). Without intrinsics, nothing can be placed in 3D,
    and the tools that need them say so instead of guessing.
    """
    try:
        coeffs = session.get_intrinsic_mat()
        fx, fy = float(coeffs.fx), float(coeffs.fy)
        cx, cy = float(coeffs.tx), float(coeffs.ty)
    except Exception:                                   # noqa: BLE001
        return None
    rgb_h, rgb_w = int(rgb_shape[0]), int(rgb_shape[1])
    depth_h, depth_w = int(depth_shape[0]), int(depth_shape[1])
    return {"fx": fx, "fy": fy, "cx": cx, "cy": cy, "rgb_size": [rgb_w, rgb_h],
            "depth_size": [depth_w, depth_h],
            "depth_to_rgb_scale": [rgb_w / depth_w, rgb_h / depth_h],
            "frame": "camera (x right, y down, z forward, metres)"}


def read_up(session) -> list | None:
    """Which way is up, in the camera frame, from the phone's own pose tracking.

    Record3D streams the device pose (ARKit world tracking, gravity-aligned with +y
    up). Rotating world-up into the camera frame tells every analysis which surfaces
    are horizontal — the table — on any bench, without being told where it is. Not
    every camera mode tracks pose; then this is None and the tools say so.
    """
    try:
        pose = session.get_camera_pose()
        qx, qy, qz, qw = float(pose.qx), float(pose.qy), float(pose.qz), float(pose.qw)
    except Exception:                                   # noqa: BLE001
        return None
    norm = (qx * qx + qy * qy + qz * qz + qw * qw) ** 0.5
    if norm < 1e-6 or (abs(qx) + abs(qy) + abs(qz) < 1e-9):
        return None        # an identity pose is "not tracking", not a measurement
    qx, qy, qz, qw = qx / norm, qy / norm, qz / norm, qw / norm
    # Rotation camera->world (ARKit camera: x right, y up, z backward).
    r = [[1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
         [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
         [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)]]
    up_arkit_cam = [r[1][0], r[1][1], r[1][2]]          # world +y expressed in camera
    # ARKit camera axes -> ours (x right, y down, z forward): flip y and z.
    return [round(up_arkit_cam[0], 5), round(-up_arkit_cam[1], 5), round(-up_arkit_cam[2], 5)]


def read_confidence(session, depth_shape) -> np.ndarray | None:
    """The phone's own confidence for each depth pixel (ARKit: 0 low, 1 medium, 2 high), or None.

    The 256 x 192 depth map is filled in from far fewer measured points, so every pixel
    carries a number whether or not a measurement stands behind it. This map is the only
    thing the phone says about which ones to believe; it was not kept before 2026-12-05.
    """
    try:
        confidence = np.asarray(session.get_confidence_frame())
    except Exception:                                   # noqa: BLE001 - an older app sends none
        return None
    if confidence.shape != tuple(depth_shape):
        return None
    return confidence.astype(np.uint8)


def confidence_meta(name: str, confidence) -> dict:
    if confidence is None:
        return {"depth_confidence": None}
    counts = np.bincount(confidence.ravel(), minlength=3)[:3] / max(confidence.size, 1)
    return {"depth_confidence": {"file": f"{name}.confidence.npy",
                                 "levels": "0 low, 1 medium, 2 high (the phone's own estimate)",
                                 "fraction_low_medium_high": [round(float(v), 4) for v in counts]}}


def run(udid: str, name: str, fps: float, jpeg_quality: int, max_width: int,
        rotate_cw_deg: int = 0) -> int:
    from record3d import Record3DStream

    # Wait for the camera rather than exiting: an unplugged phone is a state to
    # report, not a crash to restart every ten seconds.
    while True:
        devices = Record3DStream.get_connected_devices()
        match = [d for d in devices if getattr(d, "udid", "") == udid]
        if match:
            break
        write_atomic(FRAMES / f"{name}.json", json.dumps(
            {"camera": name, "udid": udid, "unix_s": time.time(),
             "error": "camera not connected — is the phone plugged in with Record3D "
                      "open in USB streaming mode?"}).encode())
        time.sleep(10.0)

    ready = threading.Event()
    session = Record3DStream()
    session.on_new_frame = ready.set
    session.connect(match[0])
    print(json.dumps({"camera": name, "udid": udid, "state": "connected"}), flush=True)

    period = 1.0 / fps
    published = 0
    intrinsics = None
    last_frame = time.monotonic()
    while True:
        started = time.monotonic()
        if not ready.wait(5.0):
            stalled = time.monotonic() - last_frame
            write_atomic(FRAMES / f"{name}.json", json.dumps(
                {"camera": name, "udid": udid, "unix_s": time.time(),
                 "error": f"no fresh frame for {stalled:.0f} s — is the Record3D app still streaming?",
                 "frames_published": published}).encode())
            if stalled > RECONNECT_AFTER_S:
                # A session connected before the phone started (or after it was
                # restarted) never receives anything; the supervisor restarts this
                # broker, which connects afresh.
                print(json.dumps({"camera": name, "state": "reconnecting", "stalled_s": round(stalled)}), flush=True)
                return 3
            continue
        last_frame = time.monotonic()
        ready.clear()
        try:
            rgb = np.asarray(session.get_rgb_frame())
            depth = np.asarray(session.get_depth_frame())
        except Exception as exc:  # noqa: BLE001 - publish the failure, keep serving
            write_atomic(FRAMES / f"{name}.json", json.dumps(
                {"camera": name, "unix_s": time.time(),
                 "error": f"{type(exc).__name__}: {exc}"}).encode())
            time.sleep(period)
            continue

        raw = Image.fromarray(rgb).convert("RGB")
        # The analysis frame: native resolution, never rotated, so its pixels line
        # up with the depth array (scaled by the published factor). The display
        # JPEG below may be rotated and shrunk for people; this one is for code.
        buf_raw = BytesIO()
        raw.save(buf_raw, "JPEG", quality=92)
        write_atomic(FRAMES / f"{name}.analysis.jpg", buf_raw.getvalue())
        image = raw
        rotate_cw_deg = live_rotation(name, rotate_cw_deg)
        if rotate_cw_deg:
            # Display only. The depth array keeps its original orientation, because
            # anything that measures with it relies on the pixel correspondence.
            image = image.rotate(-rotate_cw_deg, expand=True)
        if image.width > max_width:
            image = image.resize((max_width, int(image.height * max_width / image.width)))
        buf = BytesIO()
        image.save(buf, "JPEG", quality=jpeg_quality)
        write_atomic(FRAMES / f"{name}.jpg", buf.getvalue())
        depth_tmp = FRAMES / f"{name}.depth.{os.getpid()}.tmp.npy"
        np.save(depth_tmp, depth)
        os.replace(depth_tmp, FRAMES / f"{name}.depth.npy")
        confidence = read_confidence(session, depth.shape)
        if confidence is not None:
            conf_tmp = FRAMES / f"{name}.confidence.{os.getpid()}.tmp.npy"
            np.save(conf_tmp, confidence)
            os.replace(conf_tmp, FRAMES / f"{name}.confidence.npy")

        if intrinsics is None or intrinsics.get("rgb_size") != [int(rgb.shape[1]), int(rgb.shape[0])] \
                or intrinsics.get("depth_size") != [int(depth.shape[1]), int(depth.shape[0])]:
            # Also when the phone switches between its front and rear camera mid-stream:
            # the old intrinsics would place every pixel wrongly.
            intrinsics = read_intrinsics(session, rgb.shape, depth.shape)
            try:    # Record3D: 0 = front TrueDepth, 1 = rear LiDAR
                sensor = {0: "front TrueDepth", 1: "rear LiDAR"}.get(int(session.get_device_type()), "unknown")
            except Exception:                           # noqa: BLE001
                sensor = "unknown"
        up = read_up(session)
        valid = depth[np.isfinite(depth) & (depth > 0)]
        published += 1
        write_atomic(FRAMES / f"{name}.json", json.dumps({
            "camera": name, "udid": udid, "unix_s": time.time(), "error": None,
            "rgb_shape": list(rgb.shape), "depth_shape": list(depth.shape),
            "depth_valid_fraction": round(float(valid.size / depth.size), 4) if depth.size else 0.0,
            "depth_median_m": round(float(np.median(valid)), 4) if valid.size else None,
            "frames_published": published,
            "intrinsics": intrinsics,
            "up_in_camera": up,
            "analysis_frame": f"{name}.analysis.jpg",
            "display_rotated_cw_deg": rotate_cw_deg,
            "sensor": sensor,
            **confidence_meta(name, confidence),
        }).encode())

        time.sleep(max(0.0, period - (time.monotonic() - started)))


def run_realsense(serial: str, name: str, fps: float, jpeg_quality: int, max_width: int,
                  rotate_cw_deg: int = 0, stereo_pair: bool = False) -> int:
    """The same files as a Record3D camera, from an Intel RealSense (D405/D435/D455).

    Depth is aligned to the colour image (rs.align), so depth_to_rgb_scale is 1 and
    every tool that measures — calibration, tags, find_object, check_path — reads it
    as it reads an iPhone. A D435 has no IMU, so `up_in_camera` is None: give the
    camera a table_point in site/registry/devices.json, as for a front TrueDepth camera.
    """
    import pyrealsense2 as rs
    period, published = 1.0 / fps, 0
    pair_refused = False
    while True:      # unplugged and plugged back (2026-11-24): find it and start it again
        found = [d for d in rs.context().devices if d.get_info(rs.camera_info.serial_number) == serial]
        if not found:
            write_atomic(FRAMES / f"{name}.json", json.dumps(
                {"camera": name, "serial": serial, "unix_s": time.time(), "frames_published": published,
                 "error": "RealSense not connected — plug it into a USB 3 port"}).encode())
            time.sleep(10.0)
            continue
        usb = found[0].get_info(rs.camera_info.usb_type_descriptor) \
            if found[0].supports(rs.camera_info.usb_type_descriptor) else None
        pipeline, config = rs.pipeline(), rs.config()
        config.enable_device(serial)
        config.enable_stream(rs.stream.color, 640, 480, rs.format.rgb8, 15)
        config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 15)
        if stereo_pair and not pair_refused:                                 # the two imagers themselves, for a learned stereo matcher
            config.enable_stream(rs.stream.infrared, 1, 640, 480, rs.format.y8, 15)
            config.enable_stream(rs.stream.infrared, 2, 640, 480, rs.format.y8, 15)
        try:
            profile = pipeline.start(config)
        except RuntimeError as exc:
            write_atomic(FRAMES / f"{name}.json", json.dumps(
                {"camera": name, "serial": serial, "unix_s": time.time(), "usb": usb, "frames_published": published,
                 "error": f"RealSense found but would not start (USB {usb}): {exc}"}).encode())
            pair_refused = stereo_pair                  # the picture and depth matter more than the pair: next try
            time.sleep(5.0)                             # asks for colour and depth alone
            continue
        published = _stream_realsense(rs, pipeline, profile, serial, name, period, published, usb,
                                      jpeg_quality, max_width, rotate_cw_deg, stereo_pair and not pair_refused)
        print(json.dumps({"camera": name, "serial": serial, "state": "lost; looking for it again"}), flush=True)
        time.sleep(2.0)


def tune_realsense_depth(rs, profile) -> dict:
    """The dense preset and the projector at full power, and what the camera then reports.

    With the camera's defaults (preset 0, laser 150 of 360) the D435 on the right table gave
    depth in 12 % of its pixels: nothing on the wall, a third of the table. The dense preset
    with the laser at its maximum gave 67 % in the same scene (2026-12-05).
    """
    applied = {}
    try:
        sensor = profile.get_device().first_depth_sensor()
        wanted = (("visual_preset", rs.option.visual_preset, float(int(rs.rs400_visual_preset.high_density))),
                  ("laser_power", rs.option.laser_power, None))
        for label, option, value in wanted:
            if not sensor.supports(option):
                continue
            sensor.set_option(option, sensor.get_option_range(option).max if value is None else value)
            applied[label] = float(sensor.get_option(option))
    except Exception as exc:                            # noqa: BLE001 - keep streaming with what the camera has
        applied["error"] = f"{type(exc).__name__}: {exc}"[:160]
    return applied


def stereo_geometry(rs, profile) -> dict | None:
    """What turns a disparity between the two imagers into metres: the left imager's pinhole and the distance to
    the right one (operator, 2026-12-16: try NVIDIA's FoundationStereo on the D405; api/see/stereo_depth)."""
    try:
        left = profile.get_stream(rs.stream.infrared, 1).as_video_stream_profile()
        right = profile.get_stream(rs.stream.infrared, 2).as_video_stream_profile()
        k = left.get_intrinsics()
        return {"fx": k.fx, "fy": k.fy, "cx": k.ppx, "cy": k.ppy, "size": [k.width, k.height],
                "baseline_m": abs(float(left.get_extrinsics_to(right).translation[0])),
                "frame": "left imager, rectified (x right, y down, z forward)"}
    except Exception:                                   # noqa: BLE001 - a model without the two streams
        return None


def _stream_realsense(rs, pipeline, profile, serial: str, name: str, period: float, published: int,
                      usb, jpeg_quality: int, max_width: int, rotate_cw_deg: int, stereo_pair: bool = False) -> int:
    """Publish frames until the camera stops giving them (three misses in a row: unplugged or
    stalled); then stop the pipeline and return the running count, so the caller starts over."""
    depth_settings = tune_realsense_depth(rs, profile)
    scale = profile.get_device().first_depth_sensor().get_depth_scale()
    align = rs.align(rs.stream.color)
    k = profile.get_stream(rs.stream.color).as_video_stream_profile().get_intrinsics()
    intrinsics = {"fx": k.fx, "fy": k.fy, "cx": k.ppx, "cy": k.ppy, "rgb_size": [k.width, k.height],
                  "depth_size": [k.width, k.height], "depth_to_rgb_scale": [1.0, 1.0],
                  "distortion": {"model": str(k.model), "coeffs": list(k.coeffs)},
                  "frame": "camera (x right, y down, z forward, metres); depth aligned to colour"}
    print(json.dumps({"camera": name, "serial": serial, "state": "connected", "usb": usb,
                      "depth_settings": depth_settings}), flush=True)
    stereo = stereo_geometry(rs, profile) if stereo_pair else None
    if stereo:
        stereo = {**stereo, "left": f"{name}.left.png", "right": f"{name}.right.png"}
    misses = 0
    try:
        while True:
            started = time.monotonic()
            try:
                unaligned = pipeline.wait_for_frames(5000)
                frames = align.process(unaligned)
            except RuntimeError as exc:
                misses += 1
                write_atomic(FRAMES / f"{name}.json", json.dumps(
                    {"camera": name, "serial": serial, "unix_s": time.time(), "usb": usb,
                     "error": f"no fresh frame: {exc}", "frames_published": published}).encode())
                if misses >= 3:
                    return published
                time.sleep(1.0)
                continue
            misses = 0
            color, depth_frame = frames.get_color_frame(), frames.get_depth_frame()
            if not color or not depth_frame:
                continue
            rgb = np.asanyarray(color.get_data()).copy()
            depth = np.asanyarray(depth_frame.get_data()).astype(np.float32) * float(scale)
            raw = Image.fromarray(rgb).convert("RGB")
            buf_raw = BytesIO()
            raw.save(buf_raw, "JPEG", quality=92)
            write_atomic(FRAMES / f"{name}.analysis.jpg", buf_raw.getvalue())
            rotate_cw_deg = live_rotation(name, rotate_cw_deg)
            image = raw.rotate(-rotate_cw_deg, expand=True) if rotate_cw_deg else raw
            if image.width > max_width:
                image = image.resize((max_width, int(image.height * max_width / image.width)))
            buf = BytesIO()
            image.save(buf, "JPEG", quality=jpeg_quality)
            write_atomic(FRAMES / f"{name}.jpg", buf.getvalue())
            depth_tmp = FRAMES / f"{name}.depth.{os.getpid()}.tmp.npy"
            np.save(depth_tmp, depth)
            os.replace(depth_tmp, FRAMES / f"{name}.depth.npy")
            if stereo:                                  # lossless: a matcher reads fine texture
                for index, side in ((1, "left"), (2, "right")):
                    ir = unaligned.get_infrared_frame(index)
                    if ir:
                        b = BytesIO()
                        Image.fromarray(np.asanyarray(ir.get_data())).save(b, "PNG", compress_level=1)
                        write_atomic(FRAMES / f"{name}.{side}.png", b.getvalue())
            valid = depth[np.isfinite(depth) & (depth > 0)]
            published += 1
            write_atomic(FRAMES / f"{name}.json", json.dumps({
                "camera": name, "udid": f"rs-{serial}", "serial": serial, "unix_s": time.time(), "error": None, "usb": usb, "depth_settings": depth_settings,
                "rgb_shape": list(rgb.shape), "depth_shape": list(depth.shape),
                "depth_valid_fraction": round(float(valid.size / depth.size), 4) if depth.size else 0.0,
                "depth_median_m": round(float(np.median(valid)), 4) if valid.size else None,
                "frames_published": published, "intrinsics": intrinsics, "up_in_camera": None,
                "analysis_frame": f"{name}.analysis.jpg", "display_rotated_cw_deg": rotate_cw_deg,
                "stereo": stereo, "source": "realsense"}).encode())
            time.sleep(max(0.0, period - (time.monotonic() - started)))
    finally:
        try:
            pipeline.stop()
        except RuntimeError:                              # already gone with the device
            pass


def run_uvc(device: str, name: str, fps: float, jpeg_quality: int, max_width: int, rotate_cw_deg: int = 0,
            size: tuple[int, int] | None = None) -> int:
    """A plain USB (UVC) camera — a wrist camera on an SO-101, a webcam — through OpenCV:
    the same `.jpg`, `.analysis.jpg` and `.json` as the other cameras and no depth file, so
    `look` and `capture` show it while anything that measures sees `depth: none` and says
    so. `device` is a /dev/v4l/by-id path (stable across replugs) or /dev/videoN.
    (partnerlab, 2026-11-04: the SO-101 kit's camera had no way into the hub.)"""
    import cv2
    period, published, cap = 1.0 / fps, 0, None
    while True:
        started = time.monotonic()
        if cap is None or not cap.isOpened():
            cap = cv2.VideoCapture(device)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                if size:
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
                print(json.dumps({"camera": name, "device": device, "state": "connected"}), flush=True)
            else:
                write_atomic(FRAMES / f"{name}.json", json.dumps(
                    {"camera": name, "udid": f"uvc:{device}", "unix_s": time.time(),
                     "error": f"cannot open {device}; is the camera plugged in?"}).encode())
                time.sleep(5.0)
                continue
        ok, bgr = cap.read()
        if not ok:
            write_atomic(FRAMES / f"{name}.json", json.dumps(
                {"camera": name, "udid": f"uvc:{device}", "unix_s": time.time(), "error": "no frame",
                 "frames_published": published}).encode())
            cap.release()
            cap = None
            time.sleep(2.0)
            continue
        published += 1
        rotate_cw_deg = _publish_uvc(device, name, bgr, published, jpeg_quality, max_width, rotate_cw_deg)
        time.sleep(max(0.0, period - (time.monotonic() - started)))


def _publish_uvc(device: str, name: str, bgr, published: int, jpeg_quality: int, max_width: int,
                 rotate_cw_deg: int, extra: dict | None = None) -> int:
    """Publish one frame of a USB camera (`.analysis.jpg`, `.jpg`, `.json`); returns the rotation used."""
    rgb = bgr[:, :, ::-1]
    raw = Image.fromarray(rgb).convert("RGB")
    buf_raw = BytesIO()
    raw.save(buf_raw, "JPEG", quality=92)
    write_atomic(FRAMES / f"{name}.analysis.jpg", buf_raw.getvalue())
    rotate_cw_deg = live_rotation(name, rotate_cw_deg)
    image = raw.rotate(-rotate_cw_deg, expand=True) if rotate_cw_deg else raw
    if image.width > max_width:
        image = image.resize((max_width, int(image.height * max_width / image.width)))
    buf = BytesIO()
    image.save(buf, "JPEG", quality=jpeg_quality)
    write_atomic(FRAMES / f"{name}.jpg", buf.getvalue())
    write_atomic(FRAMES / f"{name}.json", json.dumps({
        "camera": name, "udid": f"uvc:{device}", "device": device, "unix_s": time.time(), "error": None,
        "rgb_shape": list(rgb.shape), "depth_shape": [], "depth": "none (RGB-only USB camera)",
        "depth_valid_fraction": 0.0, "depth_median_m": None, "frames_published": published,
        "intrinsics": None, "up_in_camera": None, "analysis_frame": f"{name}.analysis.jpg",
        "display_rotated_cw_deg": rotate_cw_deg, "source": "uvc", **(extra or {})}).encode())
    return rotate_cw_deg


def register_depth(depth_m: np.ndarray, k_depth: dict, k_rgb: dict, rotation, translation_m,
                   rgb_shape: tuple[int, int]) -> np.ndarray:
    """A depth camera's image as the colour camera beside it sees it: every depth pixel carried into
    the colour camera's frame (P_colour = R P_depth + t) and drawn where it lands, the nearest winning.

    Each point is drawn two pixels square: the colour image is a little finer than the depth image, and
    single pixels would leave a lattice of holes. Metres in, metres out; 0 where nothing was measured.
    """
    height, width = rgb_shape
    v, u = np.nonzero(depth_m > 0)
    z = depth_m[v, u].astype(np.float64)
    points = np.stack([(u - k_depth["cx"]) * z / k_depth["fx"], (v - k_depth["cy"]) * z / k_depth["fy"], z], axis=1)
    points = points @ np.asarray(rotation, float).reshape(3, 3).T + np.asarray(translation_m, float)
    points = points[points[:, 2] > 0.05]
    out = np.zeros((height, width), np.float32)
    if not len(points):
        return out
    points = points[np.argsort(-points[:, 2])]                    # far first, so that near overwrites
    uc = np.floor(k_rgb["fx"] * points[:, 0] / points[:, 2] + k_rgb["cx"]).astype(int)
    vc = np.floor(k_rgb["fy"] * points[:, 1] / points[:, 2] + k_rgb["cy"]).astype(int)
    for du in (0, 1):
        for dv in (0, 1):
            x, y = uc + du, vc + dv
            inside = (x >= 0) & (x < width) & (y >= 0) & (y < height)
            out[y[inside], x[inside]] = points[inside, 2]
    return out


class OrbbecDepth:
    """The depth stream of an Orbbec OpenNI-protocol camera (Dabai DC1) through the maker's SDK v1, read in
    a thread; `newest()` gives the latest depth image, in metres, in the depth camera's own frame.

    Only the depth: the colour picture stays with OpenCV, as before. The SDK is not a package of the hub's
    environment (its v1 has no working Linux wheel; docs/DEPLOY.md says how it was built) and is found at
    the camera's `sdk_path` in site/registry/devices.json.
    """

    def __init__(self, sdk_path: str, size=(640, 400), fps: int = 10):
        if sdk_path not in sys.path:
            sys.path.insert(0, sdk_path)
        import pyorbbecsdk as ob
        ob.Context.set_logger_level(ob.OBLogLevel.ERROR)
        self.ob, self.pipeline = ob, ob.Pipeline()
        profiles = self.pipeline.get_stream_profile_list(ob.OBSensorType.DEPTH_SENSOR)
        try:
            profile = profiles.get_video_stream_profile(size[0], size[1], ob.OBFormat.Y11, fps)
        except Exception:                               # noqa: BLE001 - another model: what it offers first
            profile = profiles.get_default_video_stream_profile()
        config = ob.Config()
        config.enable_stream(profile)
        self.pipeline.start(config)
        param = self.pipeline.get_camera_param()
        self.k_depth = {k: float(getattr(param.depth_intrinsic, k)) for k in ("fx", "fy", "cx", "cy")}
        self.k_rgb = {k: float(getattr(param.rgb_intrinsic, k)) for k in ("fx", "fy", "cx", "cy")}
        self.rgb_size = [int(param.rgb_intrinsic.width), int(param.rgb_intrinsic.height)]
        self.rotation = np.asarray(param.transform.rot, float).reshape(-1).tolist()          # row-major 3 x 3
        self.translation_m = (np.asarray(param.transform.transform, float).reshape(-1) / 1000.0).tolist()   # the SDK's name for the translation, mm
        self.depth_size = [int(profile.get_width()), int(profile.get_height())]
        self.frame, self.frame_s, self.error = None, 0.0, None
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self):
        while True:
            try:
                frames = self.pipeline.wait_for_frames(1000)
                depth = None if frames is None else frames.get_depth_frame()
                if depth is None:
                    continue
                image = np.frombuffer(depth.get_data(), dtype=np.uint16).reshape(depth.get_height(), depth.get_width())
                self.frame = image.astype(np.float32) * (float(depth.get_depth_scale()) / 1000.0)
                self.frame_s, self.error = time.monotonic(), None
            except Exception as exc:                    # noqa: BLE001 - said in the metadata, retried by the caller
                self.error = f"{type(exc).__name__}: {str(exc)[:120]}"
                time.sleep(1.0)

    def newest(self):
        """(depth in metres in the depth camera's frame, its age in seconds), or (None, None) before the first."""
        if self.frame is None:
            return None, None
        return self.frame, time.monotonic() - self.frame_s

    def intrinsics_for(self, rgb_shape) -> dict:
        """The colour camera's intrinsics at the size OpenCV delivers, for depth registered to that picture."""
        height, width = int(rgb_shape[0]), int(rgb_shape[1])
        sx, sy = width / self.rgb_size[0], height / self.rgb_size[1]
        return {"fx": self.k_rgb["fx"] * sx, "fy": self.k_rgb["fy"] * sy, "cx": self.k_rgb["cx"] * sx,
                "cy": self.k_rgb["cy"] * sy, "rgb_size": [width, height], "depth_size": [width, height],
                "depth_to_rgb_scale": [1.0, 1.0],
                "frame": "camera (x right, y down, z forward, metres); depth registered to colour"}


def run_orbbec(cfg: dict, name: str, fps: float, jpeg_quality: int, max_width: int, rotate_cw_deg: int = 0) -> int:
    """An Orbbec camera: its colour picture through OpenCV like any USB camera, and its depth through the
    maker's SDK, registered to that picture, so that it publishes what the phones and the RealSense do
    (`.depth.npy` pixel for pixel under `.analysis.jpg`, intrinsics in the metadata).

    Without the SDK, or while the depth sensor cannot be opened (its permission: admin/site/
    81-wetrobo-orbbec.rules), the colour picture goes on as before and the metadata says why there is no
    depth; the depth is tried again every minute.
    """
    import cv2
    device = cfg.get("device")
    period, published, cap, depth_source, tried_s, why = 1.0 / fps, 0, None, None, -1e9, "not tried yet"
    while True:
        started = time.monotonic()
        if depth_source is None and cfg.get("sdk_path") and started - tried_s > 60.0:
            tried_s = started
            try:
                depth_source = OrbbecDepth(cfg["sdk_path"])
                print(json.dumps({"camera": name, "state": "depth connected", "depth_size": depth_source.depth_size}),
                      flush=True)
            except Exception as exc:                    # noqa: BLE001 - colour goes on; the reason is published
                why = f"{type(exc).__name__}: {str(exc)[:160]}"
                print(json.dumps({"camera": name, "state": "no depth", "why": why}), flush=True)
        if cap is None or not cap.isOpened():
            cap = cv2.VideoCapture(device)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                print(json.dumps({"camera": name, "device": device, "state": "connected"}), flush=True)
            else:
                write_atomic(FRAMES / f"{name}.json", json.dumps(
                    {"camera": name, "udid": f"uvc:{device}", "unix_s": time.time(),
                     "error": f"cannot open {device}; is the camera plugged in?"}).encode())
                time.sleep(5.0)
                continue
        ok, bgr = cap.read()
        if not ok:
            write_atomic(FRAMES / f"{name}.json", json.dumps(
                {"camera": name, "udid": f"uvc:{device}", "unix_s": time.time(), "error": "no frame",
                 "frames_published": published}).encode())
            cap.release()
            cap = None
            time.sleep(2.0)
            continue
        extra = {"source": "orbbec", "depth": f"none ({why if depth_source is None else depth_source.error or 'no frame yet'})"}
        raw_depth, age = depth_source.newest() if depth_source is not None else (None, None)
        if raw_depth is not None and age < 2.0:
            depth = register_depth(raw_depth, depth_source.k_depth, depth_source.intrinsics_for(bgr.shape),
                                   depth_source.rotation, depth_source.translation_m, bgr.shape[:2])
            depth_tmp = FRAMES / f"{name}.depth.{os.getpid()}.tmp.npy"
            np.save(depth_tmp, depth)
            os.replace(depth_tmp, FRAMES / f"{name}.depth.npy")
            valid = depth[depth > 0]
            extra = {"source": "orbbec", "sensor": "structured light (Orbbec SDK v1)", "depth": "registered to colour",
                     "depth_shape": list(depth.shape), "depth_age_s": round(age, 2),
                     "depth_valid_fraction": round(float(valid.size / depth.size), 4),
                     "depth_median_m": round(float(np.median(valid)), 4) if valid.size else None,
                     "intrinsics": depth_source.intrinsics_for(bgr.shape)}
        published += 1
        rotate_cw_deg = _publish_uvc(device, name, bgr, published, jpeg_quality, max_width, rotate_cw_deg, extra)
        time.sleep(max(0.0, period - (time.monotonic() - started)))


TURN_WINDOW_S = 10.0      # a broker that has not asked for its turn for this long is not waited for


STREAM_CHECK_S = 0.5     # a camera streaming for its arm looks this often whether another camera needs the bus
STREAM_BEAT_S = 3.0      # a streaming mark not renewed for this long was left by a broker that stopped
IDLE_TURN_S = 60.0       # while an arm is in use, the group's other cameras still get a frame this often
WANT_S = 30.0            # a frame asked for (FRAMES/<camera>.want, multiview.next_turn) gets a turn this long


def turn_choice(state: dict, name: str, busy: set, wanted: set, now: float) -> str:
    """What one camera of a turn group may do now: "wait", "turn" (stream for one frame) or "stream" (keep streaming
    until another camera needs the bus).

    Without an arm in use, the turn goes to the waiting camera served longest ago, so each camera gets a frame every
    round. While an arm is in use (`busy`: the wrist cameras of leased arms), the turns are only for those cameras,
    for a camera someone asked a frame of (`wanted`: snapshot_all waits up to 20 s for one) and for one not served for
    IDLE_TURN_S; and a busy camera alone among them streams without stopping, at the broker's rate instead of one
    frame every 6 s (operator, 2026-12-11: 「腕を使ってる間はWristは6秒に一回の切り替えやめて、動いてる腕をずっと
    録画するようにしたほうがいいかな？」). Two arms in use share the bus a frame each, about 3 s apart.
    """
    streaming = state.get("streaming") or {}
    if streaming.get("name") not in (None, name) and now - float(streaming.get("beat_s", 0.0)) < STREAM_BEAT_S:
        return "wait"
    waiting, served = state.get("waiting", {}), state.get("served", {})
    live = [n for n, t in waiting.items() if now - t < TURN_WINDOW_S]
    if name not in live:
        live.append(name)
    first = [n for n in live if n in busy or n in wanted or (busy and now - served.get(n, 0.0) > IDLE_TURN_S)]
    pool = first or live
    if min(pool, key=lambda n: (served.get(n, 0.0), n)) != name:
        return "wait"
    return "stream" if name in busy and pool == [name] else "turn"


def _busy_cameras(group: str) -> set:
    """The cameras of a turn group on the wrist of an arm that is leased now (and not set to take turns anyway)."""
    try:
        from hub import leases
        arms = set(leases.all_leases())
        return {cfg["name"] for cfg in registry.devices().get("cameras", {}).values()
                if cfg.get("turn_group") == group and cfg.get("wrist_of") in arms
                and cfg.get("stream_while_leased", True)}
    except Exception:                                   # noqa: BLE001 - unreadable now: no arm counts as in use
        return set()


def _wanted(names, began: dict, now: float) -> set:
    """Cameras someone asked a frame of (multiview.next_turn writes the time into FRAMES/<camera>.want) whose turn has
    not begun since."""
    out = set()
    for n in names:
        try:
            want_s = float((FRAMES / f"{n}.want").read_text())
        except (OSError, ValueError):
            continue
        if now - want_s < WANT_S and want_s >= began.get(n, 0.0):
            out.add(n)
    return out


class _Busy:
    """The busy cameras of a group, read at most once a second (the lease store is a database)."""

    def __init__(self, group: str):
        self.group, self.read_s, self.names = group, -1e9, set()

    def __call__(self) -> set:
        if time.monotonic() - self.read_s > 1.0:
            self.names, self.read_s = _busy_cameras(self.group), time.monotonic()
        return self.names


def _read_turns(state_path: Path) -> dict:
    try:
        state = json.loads(state_path.read_text())
    except (OSError, json.JSONDecodeError):
        state = {}
    for key in ("waiting", "served", "began"):
        state.setdefault(key, {})
    return state


def _take_turn(group: str, name: str, busy=None):
    """Wait for this camera's turn in its group; returns the held lock, the group's state, its path and the turn's
    kind ("turn" or "stream", see turn_choice).

    Cameras that cannot stream together take turns (firstbench, 2026-12-01: four identical USB camera modules on one
    USB 2.0 hub; each reserves about half the bus whatever its resolution, so a second one's STREAMON fails with
    "No space left on device"). One broker at a time holds the group's lock and decides; a camera that streams on
    for its arm lets go of the lock and keeps a mark in the state instead.
    """
    busy = busy or (lambda: set())
    lock = (FRAMES / f"{group}.turn.lock").open("a+")
    state_path = FRAMES / f"{group}.turn.json"
    while True:
        fcntl.flock(lock, fcntl.LOCK_EX)
        now = time.time()
        state = _read_turns(state_path)
        state["waiting"][name] = now
        live = [n for n, t in state["waiting"].items() if now - t < TURN_WINDOW_S]
        choice = turn_choice(state, name, busy(), _wanted(set(live) | {name}, state["began"], now), now)
        if choice != "wait":
            state["began"][name] = now
            return lock, state, state_path, choice
        write_atomic(state_path, json.dumps(state).encode())
        fcntl.flock(lock, fcntl.LOCK_UN)
        time.sleep(0.25 if state.get("streaming") else 0.02)


def _stream_mark(group: str, name: str, busy, end: bool = False, error: str | None = None) -> bool:
    """Renew (or, with `end`, clear) a streaming camera's mark; True while it should go on streaming."""
    state_path = FRAMES / f"{group}.turn.json"
    with (FRAMES / f"{group}.turn.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            now = time.time()
            state = _read_turns(state_path)
            live = [n for n, t in state["waiting"].items() if now - t < TURN_WINDOW_S] + [name]
            go = not end and turn_choice({**state, "streaming": None}, name, busy(),
                                         _wanted(set(live), state["began"], now), now) == "stream"
            if go or not end:                        # still holding the device: the mark stays until it is let go
                state["streaming"] = {"name": name, "beat_s": now}
            else:
                state["streaming"] = None
                state["served"][name] = now
                if error:
                    state["waiting"].pop(name, None)
            write_atomic(state_path, json.dumps(state).encode())
            return go
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _stream(device: str, size: tuple[int, int] | None, settle_frames: int, fps: float, publish, keep_going):
    """Stream a camera while keep_going() says so (asked every STREAM_CHECK_S), publishing at most `fps` frames a
    second; returns an error or None. grab() alone does not decode a frame, so the ones between publications cost
    almost nothing."""
    import cv2
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    if not cap.isOpened():
        return f"cannot open {device}; is the camera plugged in?"
    try:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        if size:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
        for _ in range(1 + settle_frames):          # the first frame is a little darker than the ones that follow
            if not cap.grab():
                return "no frame"
        period, next_s, checked = 1.0 / max(fps, 0.1), 0.0, time.monotonic()
        while True:
            if not cap.grab():
                return "no frame"
            now = time.monotonic()
            if now >= next_s:
                ok, bgr = cap.retrieve()
                if ok and bgr is not None:
                    publish(bgr)
                next_s = now + period
            if now - checked >= STREAM_CHECK_S:
                checked = now
                if not keep_going():
                    return None
    finally:
        cap.release()


def _grab_turn(device: str, size: tuple[int, int] | None, settle_frames: int, tool: str | None):
    """One frame from a camera that streams only for this call: (bgr or None, error or None, timings).

    The camera modules give their first frame about 1.45 s after they are told to stream, whatever the mode
    (measured 2026-12-01), so a turn cannot be shorter than that. v4l2-ctl adds almost nothing to it (1.5 s a
    frame); OpenCV's open adds another 0.3 s, so it is the fallback where v4l2-ctl is not installed. The second
    frame is taken: the first is a little darker than the ones that follow.
    """
    import cv2
    started, steps = time.monotonic(), {}
    if tool:
        fmt = (f"width={size[0]},height={size[1]}," if size else "") + "pixelformat=MJPG"
        try:
            done = subprocess.run([tool, "-d", device, f"--set-fmt-video={fmt}", "--stream-mmap",
                                   f"--stream-skip={1 + settle_frames}", "--stream-count=1", "--stream-to=-"],
                                  capture_output=True, timeout=10)
        except subprocess.TimeoutExpired:
            return None, "no frame within 10 s", steps
        steps["grab_s"] = round(time.monotonic() - started, 3)
        if done.returncode or not done.stdout:
            said = done.stderr.decode("utf-8", "replace").strip().splitlines()
            return None, (said[-1].strip() if said else "no frame")[:160], steps
        bgr = cv2.imdecode(np.frombuffer(done.stdout, np.uint8), cv2.IMREAD_COLOR)
        return (bgr, None, steps) if bgr is not None else (None, "the frame did not decode", steps)
    cap = cv2.VideoCapture(device, cv2.CAP_V4L2)
    if not cap.isOpened():
        return None, f"cannot open {device}; is the camera plugged in?", steps
    bgr = None
    try:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        if size:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
        steps["open_s"] = round(time.monotonic() - started, 3)
        for _ in range(2 + settle_frames):
            ok, frame = cap.read()
            if not ok:
                break
            bgr = frame
    finally:
        cap.release()
    steps["grab_s"] = round(time.monotonic() - started, 3)
    return (bgr, None, steps) if bgr is not None else (None, "no frame", steps)


def run_uvc_turns(device: str, name: str, group: str, jpeg_quality: int, max_width: int, rotate_cw_deg: int = 0,
                  size: tuple[int, int] | None = None, settle_frames: int = 0, fps: float = 4.0) -> int:
    """A USB camera that shares its bus with others of its `turn_group`: stream only during its own turn, publish
    one frame a turn, as fast as the turns come round. Each frame says how long its turn took (`turn_s`) and how long
    after the previous frame it came (`interval_s`). `settle_frames` more frames are dropped first, for a camera
    whose first frames after it starts are badly exposed (these modules need none). While its arm is leased and no
    other camera of the group needs the bus, it streams on at `fps` instead (turn_choice; frames say "streaming")."""
    import shutil
    tool = shutil.which("v4l2-ctl")
    published, last_s, awake, busy = 0, None, None, _Busy(group)
    while True:
        if awake is None:                           # a handle of our own keeps the camera from USB autosuspend
            try:                                    # between turns (waking it cost 0.2 s a turn)
                awake = os.open(device, os.O_RDWR)
            except OSError:
                awake = None
        lock, state, state_path, kind = _take_turn(group, name, busy)
        if kind == "stream":
            state["streaming"] = {"name": name, "beat_s": time.time()}
            write_atomic(state_path, json.dumps(state).encode())
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()
            counts = {"published": published, "last_s": last_s, "rotate": rotate_cw_deg, "began": time.monotonic()}

            def publish(bgr):
                now = time.time()
                counts["published"] += 1
                counts["rotate"] = _publish_uvc(device, name, bgr, counts["published"], jpeg_quality, max_width,
                                                counts["rotate"],
                                                {"turn_group": group, "streaming": True,
                                                 "streaming_for_s": round(time.monotonic() - counts["began"], 1),
                                                 "interval_s": round(now - counts["last_s"], 2)
                                                 if counts["last_s"] else None})
                counts["last_s"] = now

            error = None
            try:
                error = _stream(device, size, settle_frames, fps, publish, lambda: _stream_mark(group, name, busy))
            except Exception as exc:                # noqa: BLE001 - the bus must still be passed on
                error = str(exc)[:160]
            finally:
                _stream_mark(group, name, busy, end=True, error=error)
            print(json.dumps({"camera": name, "turn_group": group, "streamed_frames": counts["published"] - published,
                              "streamed_s": round(time.monotonic() - counts["began"], 1), "error": error}), flush=True)
            published, last_s, rotate_cw_deg = counts["published"], counts["last_s"], counts["rotate"]
            if error:
                write_atomic(FRAMES / f"{name}.json", json.dumps(
                    {"camera": name, "udid": f"uvc:{device}", "unix_s": time.time(), "error": error,
                     "frames_published": published, "turn_group": group}).encode())
                time.sleep(3.0)
            continue
        started, bgr, error, steps = time.monotonic(), None, "no frame", {}
        try:
            bgr, error, steps = _grab_turn(device, size, settle_frames, tool)
        except Exception as exc:                    # noqa: BLE001 - a failed turn must still be passed on
            error = str(exc)[:160]
        finally:
            state["served"][name] = time.time()
            if error:                               # the others need not wait for a camera that gave nothing
                state["waiting"].pop(name, None)
            write_atomic(state_path, json.dumps(state).encode())
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()
        took = round(time.monotonic() - started, 3)
        if error:
            write_atomic(FRAMES / f"{name}.json", json.dumps(
                {"camera": name, "udid": f"uvc:{device}", "unix_s": time.time(), "error": error,
                 "frames_published": published, "turn_group": group}).encode())
            if awake is not None:                   # unplugged, perhaps: open it afresh next time
                os.close(awake)
                awake = None
            time.sleep(3.0)
            continue
        now = time.time()
        published += 1
        rotate_cw_deg = _publish_uvc(device, name, bgr, published, jpeg_quality, max_width, rotate_cw_deg,
                                     {"turn_group": group, "turn_s": took, **steps,
                                      "interval_s": round(now - last_s, 2) if last_s else None})
        last_s = now
        if published <= 3 or published % 200 == 0:
            print(json.dumps({"camera": name, "turn_group": group, "frame": published, "turn_s": took, **steps}),
                  flush=True)


def run_netcam(cfg: dict, name: str, fps: float, jpeg_quality: int, max_width: int, rotate_cw_deg: int = 0) -> int:
    """A camera that serves MJPEG over HTTP (an iPhone running an IP-camera app), published like a USB camera:
    colour only, no depth. A reader thread drains the stream at its own rate (30 fps) and keeps only the newest
    frame, so what is published at `fps` is never seconds behind. With "usb_forward" the phone is reached over its
    USB cable (hub/usbfwd.py, started here in a thread), so no Wi-Fi is involved. The login comes from "auth_file"
    (under state/secrets, {"user", "password"}) and is never written to the logs or the frame metadata.
    (firstbench, 2026-12-01: the microscope iPhone 11 has no LiDAR, and Record3D streams only its front camera.)"""
    import cv2
    fwd = cfg.get("usb_forward")
    if fwd:
        from hub import usbfwd
        threading.Thread(target=usbfwd.serve, args=(fwd["udid"], int(fwd["device_port"]), int(fwd["local_port"])),
                         kwargs={"log": lambda m: print(json.dumps({"camera": name, "usb_forward": m}), flush=True)},
                         daemon=True).start()
        time.sleep(0.5)
    shown = cfg["url"]                                   # what is logged and published: no password
    url = shown
    if cfg.get("auth_file"):
        auth = json.loads((ROOT / cfg["auth_file"]).read_text())
        scheme, rest = url.split("://", 1)
        url = f"{scheme}://{auth['user']}:{auth['password']}@{rest}"
    latest, lock, period, published = {"frame": None, "t": 0.0}, threading.Lock(), 1.0 / fps, 0

    def reader():
        while True:
            cap = cv2.VideoCapture(url)
            if not cap.isOpened():
                time.sleep(3.0)
                continue
            print(json.dumps({"camera": name, "url": shown, "state": "connected"}), flush=True)
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                with lock:
                    latest["frame"], latest["t"] = frame, time.time()
            cap.release()
            print(json.dumps({"camera": name, "url": shown, "state": "stream ended; reconnecting"}), flush=True)
            time.sleep(2.0)

    threading.Thread(target=reader, daemon=True).start()
    while True:
        started = time.monotonic()
        with lock:
            frame, t = latest["frame"], latest["t"]
        if frame is None or time.time() - t > 5.0:
            write_atomic(FRAMES / f"{name}.json", json.dumps(
                {"camera": name, "udid": f"netcam:{shown}", "unix_s": time.time(),
                 "error": "no picture from the phone: is the IP camera app open with its server running?",
                 "frames_published": published}).encode())
        else:
            published += 1
            rotate_cw_deg = _publish_uvc(shown, name, frame, published, jpeg_quality, max_width, rotate_cw_deg,
                                         {"source": "netcam"})
        time.sleep(max(0.0, period - (time.monotonic() - started)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--camera", required=True, help="name from site/registry/devices.json")
    parser.add_argument("--fps", type=float, default=5.0)
    parser.add_argument("--jpeg-quality", type=int, default=72)
    parser.add_argument("--max-width", type=int, default=640)
    args = parser.parse_args()

    by_name = {c["name"]: c for c in registry.cameras()}
    if args.camera not in by_name:
        parser.error(f"unknown camera {args.camera}; have {sorted(by_name)}")
    # One broker per camera, enforced here rather than hoped for: a second one
    # cannot open the device anyway, and while it tries it fights the first one
    # over the published files.
    FRAMES.mkdir(parents=True, exist_ok=True)
    lock_path = FRAMES / f"{args.camera}.lock"
    lock = lock_path.open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(json.dumps({"camera": args.camera,
                          "exit": "another broker already holds this camera"}), flush=True)
        return 0
    lock.write(f"{os.getpid()}\n")
    lock.flush()

    udid = by_name[args.camera]["udid"]
    cfg = registry.DEVICES["cameras"][udid]
    rotate = int(cfg.get("rotate_cw_deg", 0))
    if cfg.get("kind") == "derived":                    # a picture computed from another camera's (2026-12-16:
        script = ROOT / cfg["script"]                   # FoundationStereo depth of the D405, api/see/stereo_depth):
        os.execv(sys.executable, [sys.executable, "-u", str(script), "--camera", args.camera,   # the way of seeing
                                  *[str(x) for x in cfg.get("args") or []]])                   # is the unit's, not the hub's
    if cfg.get("kind") == "realsense":
        return run_realsense(cfg.get("serial", udid.removeprefix("rs-")), args.camera, args.fps,
                             args.jpeg_quality, args.max_width, rotate, bool(cfg.get("stereo_pair")))
    if cfg.get("kind") == "netcam":
        return run_netcam(cfg, args.camera, args.fps, args.jpeg_quality, args.max_width, rotate)
    if cfg.get("kind") == "orbbec":
        return run_orbbec(cfg, args.camera, args.fps, args.jpeg_quality, args.max_width, rotate)
    if cfg.get("kind") == "uvc":
        size = tuple(cfg["rgb"]) if cfg.get("rgb") else None
        if cfg.get("turn_group"):
            return run_uvc_turns(cfg.get("device", udid.removeprefix("uvc:")), args.camera, cfg["turn_group"],
                                 args.jpeg_quality, args.max_width, rotate, size,
                                 int(cfg.get("turn_settle_frames") or 0), args.fps)
        return run_uvc(cfg.get("device", udid.removeprefix("uvc:")), args.camera, args.fps,
                       args.jpeg_quality, args.max_width, rotate, size)
    return run(udid, args.camera, args.fps, args.jpeg_quality, args.max_width, rotate)


if __name__ == "__main__":
    raise SystemExit(main())
