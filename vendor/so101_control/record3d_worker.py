"""Record3D owner, isolated in the environment containing its native SDK.

Publishes atomic RGB/depth packets. No robot interface or network service.
Based on wetrobo-hub/hub/camd.py and the official Record3D demo-main.py.
"""
import argparse
import fcntl
import importlib.metadata
import json
import os
from pathlib import Path
import signal
import threading
import time
import traceback

import numpy as np
from record3d import Record3DStream


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--udid", required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    lock = (args.output / "device.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    stop, ready, lost = threading.Event(), threading.Event(), threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    def status(error):
        tmp = args.output / "status.tmp"
        tmp.write_text(json.dumps({"error": error, "unix_s": time.time()}))
        os.replace(tmp, args.output / "status.json")

    sequence = 0
    while not stop.is_set():
        session = None
        stage = "connect"
        try:
            devices = [d for d in Record3DStream.get_connected_devices() if d.udid == args.udid]
            if not devices:
                raise RuntimeError("Configured iPhone is not connected")
            session = Record3DStream()
            session.on_new_frame = ready.set
            session.on_stream_stopped = lost.set
            ready.clear()
            lost.clear()
            if not session.connect(devices[0]):
                raise RuntimeError("Record3D connection failed")
            status("Waiting for Record3D USB streaming")
            last = time.monotonic()
            while not stop.is_set():
                if lost.is_set():
                    raise RuntimeError("Record3D stream stopped")
                if not ready.wait(.25):
                    if time.monotonic() - last > 5:
                        status("No fresh Record3D frames; enable USB streaming in the app")
                    if time.monotonic() - last > 10:
                        raise RuntimeError("Record3D frame timeout; reconnecting")
                    continue
                ready.clear()
                stage = "read_rgb"
                rgb = np.asarray(session.get_rgb_frame()).copy()
                stage = "read_depth"
                depth = np.asarray(session.get_depth_frame(), dtype=np.float32).copy()
                if rgb.ndim != 3 or depth.ndim != 2 or not depth.size:
                    continue
                last = time.monotonic()
                sequence += 1
                stage = "read_metadata"
                k = session.get_intrinsic_mat()
                dtype = int(session.get_device_type())
                metadata = {
                    "sequence": sequence, "received_monotonic_s": last,
                    "received_unix_s": time.time(), "udid": args.udid,
                    "device_type": dtype, "depth_source": "LiDAR" if dtype == 1 else "TrueDepth",
                    "intrinsics_rgb": {n: float(getattr(k, n)) for n in ("fx", "fy", "tx", "ty")},
                    "rgb_size": [rgb.shape[1], rgb.shape[0]],
                    "depth_size": [depth.shape[1], depth.shape[0]],
                    "depth_to_rgb_scale": [rgb.shape[1] / depth.shape[1], rgb.shape[0] / depth.shape[0]],
                    "timestamp_kind": "host receipt; not hardware synchronized to other cameras",
                    "frame": "camera x-right y-down z-forward; metres; robot extrinsics uncalibrated",
                    "sdk_version": importlib.metadata.version("record3d"),
                    "numpy_version": np.__version__,
                }
                stage = "read_confidence"
                confidence = np.asarray(session.get_confidence_frame()).copy()
                stage = "publish"
                tmp = args.output / "frame.tmp.npz"
                np.savez_compressed(tmp, rgb=rgb, depth_m=depth, confidence=confidence,
                                    metadata=json.dumps(metadata))
                os.replace(tmp, args.output / "frame.npz")
                status(None)
                stop.wait(.1)
        except Exception as exc:
            status(f"{stage}: {exc}")
            traceback.print_exc()
        finally:
            if session is not None:
                session.disconnect()
        stop.wait(1)


if __name__ == "__main__":
    main()
