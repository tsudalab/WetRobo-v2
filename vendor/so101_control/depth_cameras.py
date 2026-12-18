"""RGB-D capture workers; camera-frame depth only, no robot motion."""
import json
from pathlib import Path
import subprocess
import threading
import time

import cv2
import numpy as np


def worker_error(root, fallback):
    """Surface the SDK failure instead of blaming an already-streaming phone."""
    try:
        error = json.loads((Path(root) / "status.json").read_text()).get("error")
        return error if isinstance(error, str) and error else fallback
    except (OSError, ValueError):
        return fallback


def image_panel(image, interpolation=cv2.INTER_AREA):
    """Fit a preview without changing the camera's aspect ratio or raw pixels."""
    height, width = image.shape[:2]
    scale = min(640 / width, 480 / height)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    resized = cv2.resize(image, size, interpolation=interpolation)
    panel = np.zeros((480, 640, 3), np.uint8)
    x, y = (640 - size[0]) // 2, (480 - size[1]) // 2
    panel[y:y + size[1], x:x + size[0]] = resized
    return panel


def depth_panel(depth, title, near=.1, far=2.):
    """Fixed metre scale, black invalid samples; never inpaint missing depth."""
    valid = np.isfinite(depth) & (depth > 0)
    scaled = np.clip((np.where(valid, depth, far) - near) / (far - near), 0, 1)
    color = cv2.applyColorMap(np.uint8((1 - scaled) * 255), cv2.COLORMAP_TURBO)
    color[~valid] = 0
    panel = image_panel(color, cv2.INTER_NEAREST)
    cv2.rectangle(panel, (0, 0), (640, 55), (20, 20, 20), -1)
    cv2.putText(panel, title, (12, 22), cv2.FONT_HERSHEY_SIMPLEX, .58, (255, 255, 255), 1)
    cv2.putText(panel, f"red <= {near:.1f}m; blue >= {far:.1f}m; black = invalid",
                (12, 45), cv2.FONT_HERSHEY_SIMPLEX, .48, (255, 255, 255), 1)
    return panel


class RGBDWorker:
    """Same fresh() protocol as api_cameras.Camera, with an atomic depth copy."""
    optional = False

    def __init__(self, name):
        self.name = name
        self.condition = threading.Condition()
        self.stopping = threading.Event()
        self.frame = self.depth = None
        self.sequence = 0
        self.error = None
        self.metadata = {}
        self.thread = threading.Thread(target=self._run, name="camera-" + name, daemon=True)
        self.thread.start()

    def _run(self):
        raise NotImplementedError("Use a camera-specific worker")

    def publish(self, frame, depth, metadata):
        with self.condition:
            self.frame, self.depth = frame.copy(), depth.copy()
            self.metadata = dict(metadata)
            self.received = metadata["received_monotonic_s"]
            self.sequence += 1
            self.error = None
            self.condition.notify_all()

    def fresh(self, after, deadline):
        with self.condition:
            boundary = self.sequence
            while True:
                if self.error:
                    raise RuntimeError(self.error)
                if (self.frame is not None and self.received > after
                        and self.sequence >= boundary + 3
                        and time.monotonic() - self.received < .5):
                    return self.frame.copy(), {
                        **self.metadata, "sequence": self.sequence, "_depth_m": self.depth.copy()}
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("No fresh RGB-D frames: " + self.name)
                self.condition.wait(min(left, .2))

    def close(self):
        self.stopping.set()
        self.thread.join(timeout=6)


class RealSenseCamera(RGBDWorker):
    def __init__(self, serial, stereo=False):
        self.serial = serial
        self.stereo = stereo
        super().__init__("realsense")

    def _run(self):
        pipeline = None
        try:
            import pyrealsense2 as rs
            pipeline, config = rs.pipeline(), rs.config()
            config.enable_device(self.serial)
            config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 15)
            config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 15)
            if self.stereo:
                config.enable_stream(rs.stream.infrared, 1, 640, 480, rs.format.y8, 15)
                config.enable_stream(rs.stream.infrared, 2, 640, 480, rs.format.y8, 15)
            profile = pipeline.start(config)
            scale = profile.get_device().first_depth_sensor().get_depth_scale()
            align = rs.align(rs.stream.color)
            warmup = time.monotonic() + 2
            while not self.stopping.is_set():
                native = pipeline.wait_for_frames(1500)
                stereo_metadata = {}
                if self.stereo:
                    left, right = native.get_infrared_frame(1), native.get_infrared_frame(2)
                    native_depth = native.get_depth_frame()
                    if not left or not right or not native_depth:
                        continue
                    stamps = [f.get_timestamp() for f in (left, right, native_depth)]
                    if max(stamps) - min(stamps) > 1:
                        raise RuntimeError("Stereo pair and native depth are not synchronized")
                    lp, rp = left.profile.as_video_stream_profile(), right.profile.as_video_stream_profile()
                    intr_left, intr_right = lp.intrinsics, rp.intrinsics
                    extr = lp.get_extrinsics_to(rp)
                    def intr_dict(k):
                        return {"fx": k.fx, "fy": k.fy, "cx": k.ppx, "cy": k.ppy,
                                "width": k.width, "height": k.height,
                                "distortion_model": str(k.model), "coeffs": list(k.coeffs)}
                    stereo_metadata["_stereo"] = {
                        "left": np.asanyarray(left.get_data()).copy(),
                        "right": np.asanyarray(right.get_data()).copy(),
                        "native_depth_m": np.asanyarray(native_depth.get_data()).astype(np.float32) * scale,
                        "intrinsics_left": intr_dict(intr_left),
                        "intrinsics_right": intr_dict(intr_right),
                        "intrinsics_native_depth": intr_dict(native_depth.profile.as_video_stream_profile().intrinsics),
                        "left_to_right_translation_m": list(extr.translation),
                        "left_to_right_rotation": list(extr.rotation),
                        "baseline_m": float(np.linalg.norm(extr.translation)),
                        "sensor_timestamps_ms": stamps,
                        "frame_numbers": [f.get_frame_number() for f in (left, right, native_depth)],
                        "source": "D405 infrared streams 1 (left), 2 (right), same frameset",
                    }
                frames = align.process(native)
                rgb, depth = frames.get_color_frame(), frames.get_depth_frame()
                if not rgb or not depth or time.monotonic() < warmup:
                    continue
                intr = depth.profile.as_video_stream_profile().intrinsics
                self.publish(np.asanyarray(rgb.get_data()),
                             np.asanyarray(depth.get_data()).astype(np.float32) * scale,
                             {**stereo_metadata,
                              "received_monotonic_s": time.monotonic(), "received_unix_s": time.time(),
                              "timestamp_kind": "host receipt; cross-camera synchronization unavailable",
                              "sensor_timestamp_ms": depth.get_timestamp(),
                              "depth_source": "RealSense D405 stereo", "serial": self.serial,
                              "depth_aligned_to_rgb": True, "depth_scale_m": scale,
                              "intrinsics_depth": {"fx": intr.fx, "fy": intr.fy, "cx": intr.ppx,
                                                   "cy": intr.ppy, "width": intr.width, "height": intr.height},
                              "frame": "camera x-right y-down z-forward; metres; robot extrinsics uncalibrated"})
        except Exception as exc:
            with self.condition:
                self.error = str(exc)
                self.condition.notify_all()
        finally:
            if pipeline is not None:
                try:
                    pipeline.stop()
                except RuntimeError:
                    pass


class Record3DCamera(RGBDWorker):
    optional = True

    def __init__(self, config, root):
        self.config, self.root = config, Path(root)
        super().__init__("record3d")

    def _run(self):
        process = None
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            with (self.root / "worker.log").open("a") as log:
                process = subprocess.Popen([
                    self.config["record3d_python"], str(Path(__file__).with_name("record3d_worker.py")),
                    "--output", str(self.root), "--udid", self.config["record3d_udid"]],
                    stdout=log, stderr=log)
            packet, last_stamp = self.root / "frame.npz", None
            while not self.stopping.wait(.05):
                if process.poll() is not None:
                    raise RuntimeError("Record3D worker exited; see " + str(self.root / "worker.log"))
                if not packet.is_file():
                    self.error = worker_error(self.root, "Waiting for first Record3D frame")
                    continue
                stamp = packet.stat().st_mtime_ns
                if stamp == last_stamp:
                    if self.frame is not None and time.monotonic() - self.received > 1:
                        self.error = worker_error(self.root, "Record3D stream stale")
                    continue
                with np.load(packet, allow_pickle=False) as data:
                    metadata = json.loads(str(data["metadata"]))
                    if time.time() - metadata["received_unix_s"] > 1:
                        self.error = worker_error(self.root, "Record3D stream stale")
                        continue
                    self.publish(cv2.cvtColor(data["rgb"], cv2.COLOR_RGB2BGR),
                                 data["depth_m"], metadata)
                last_stamp = stamp
        except Exception as exc:
            with self.condition:
                self.error = str(exc)
                self.condition.notify_all()
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
