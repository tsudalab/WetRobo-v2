"""Single-owner RGB/RGB-D cameras; fresh snapshots with explicit depth coverage."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading
import time
import uuid

import cv2
import numpy as np

DEVICES = {
    'front': '/dev/v4l/by-id/usb-046d_HD_Webcam_C615_65EFEDD0-video-index0',
    'wrist': '/dev/v4l/by-id/usb-Innomaker_Innomaker-U20CAM-1080p-S1_SN0001-video-index0',
    'realsense': '/dev/v4l/by-id/usb-Intel_R__RealSense_TM__Depth_Camera_405_Intel_R__RealSense_TM__Depth_Camera_405_231323071597-video-index4',
}


class Camera:
    def __init__(self, name, device):
        self.name, self.device = name, device
        self.condition = threading.Condition()
        self.stopping = threading.Event()
        self.frame = None
        self.sequence = 0
        self.error = None
        self.thread = threading.Thread(target=self._run, name=f'camera-{name}', daemon=True)
        self.thread.start()

    def _run(self):
        cap = cv2.VideoCapture(self.device, cv2.CAP_V4L2)
        try:
            if not cap.isOpened():
                raise RuntimeError(f'Cannot open camera {self.name}')
            if self.name != 'realsense':
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            warmup = time.monotonic() + 2
            while not self.stopping.is_set():
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError(f'Camera read failed: {self.name}')
                received = time.monotonic()
                if received < warmup:
                    continue
                with self.condition:
                    self.frame = frame.copy()
                    self.received = received
                    self.unix_s = time.time()
                    self.sequence += 1
                    self.condition.notify_all()
        except Exception as exc:
            with self.condition:
                self.error = str(exc)
                self.condition.notify_all()
        finally:
            cap.release()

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
                        'sequence': self.sequence, 'received_monotonic_s': self.received,
                        'received_unix_s': self.unix_s,
                        'timestamp_kind': 'host receipt; cameras are not hardware synchronized'}
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError(f'No fresh frames from {self.name}')
                self.condition.wait(min(left, .2))

    def close(self):
        self.stopping.set()
        self.thread.join(timeout=3)


class Cameras:
    def __init__(self, root, devices=None):
        self.root = Path(root)
        self.devices = DEVICES if devices is None else devices
        config_path = Path(__file__).with_name('depth_devices.json')
        config = json.loads(config_path.read_text()) if devices is None and config_path.exists() else None
        self.cameras = {}
        for name, device in self.devices.items():
            if name == 'realsense' and config:
                from depth_cameras import RealSenseCamera
                self.cameras[name] = RealSenseCamera(config['realsense_serial'],
                                                    stereo=config.get('realsense_stereo', False))
                self.cameras[name].optional = config.get('realsense_optional', False)
            else:
                self.cameras[name] = Camera(name, device)
        if config:
            from depth_cameras import Record3DCamera
            self.cameras['record3d'] = Record3DCamera(config, self.root.parent / 'record3d')
        self.pool = ThreadPoolExecutor(max_workers=max(1, len(self.cameras)))

    def capture(self, state_reader):
        if not self.cameras:
            raise RuntimeError('Cameras were disabled for this server')
        began = time.monotonic()
        errors = {}
        futures = {}
        for name, camera in self.cameras.items():
            if getattr(camera, 'optional', False) and (camera.frame is None or camera.error):
                errors[name] = camera.error or 'Waiting for stream'
            else:
                futures[name] = self.pool.submit(camera.fresh, began, began + 5)
        frames = {}
        for name, future in futures.items():
            try:
                frames[name] = future.result(timeout=6)
            except Exception as exc:
                if not getattr(self.cameras[name], 'optional', False):
                    raise
                errors[name] = str(exc)
        state = state_reader()
        stamp = [metadata['received_monotonic_s'] for name, (_, metadata) in frames.items()
                 if not getattr(self.cameras[name], 'optional', False)]
        skew = max(stamp) - min(stamp)
        if skew > .2 or time.monotonic() - min(stamp) > .5 or state['age_s'] > .5:
            raise RuntimeError('Observation is stale or camera frame skew exceeds 200 ms')
        folder = self.root / f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
        folder.mkdir(parents=True, exist_ok=False)
        images, panels, depths, depth_panels, capabilities = {}, [], {}, [], {}
        stereo_pairs = {}
        from depth_cameras import depth_panel, image_panel
        for name, (frame, metadata) in frames.items():
            depth = metadata.pop('_depth_m', None)
            stereo = metadata.pop('_stereo', None)
            if stereo is not None:
                stereo = dict(stereo)
                for side in ('left', 'right'):
                    path = folder / f'{name}.{side}.png'
                    if not cv2.imwrite(str(path), stereo.pop(side)):
                        raise OSError(f'Could not save {path}')
                    stereo[side + '_path'] = str(path)
                path = folder / f'{name}.native_depth_m.npy'
                np.save(path, stereo.pop('native_depth_m'), allow_pickle=False)
                stereo['native_depth_path'] = str(path)
                stereo_pairs[name] = stereo
            path = folder / f'{name}.jpg'
            if not cv2.imwrite(str(path), frame):
                raise OSError(f'Could not save {path}')
            images[name] = {'path': str(path), **metadata}
            panel = image_panel(frame)
            cv2.rectangle(panel, (0, 0), (210, 32), (25, 25, 25), -1)
            cv2.putText(panel, name, (10, 23), cv2.FONT_HERSHEY_SIMPLEX,
                        .65, (255, 255, 255), 1, cv2.LINE_AA)
            panels.append(panel)
            capabilities[name] = {'rgb': True, 'measured_depth': depth is not None}
            if depth is not None:
                depth_path = folder / f'{name}.depth_m.npy'
                np.save(depth_path, depth, allow_pickle=False)
                valid = np.isfinite(depth) & (depth > 0)
                dpanel = depth_panel(depth, name + ' | ' + metadata['depth_source'])
                preview = folder / f'{name}.depth.png'
                if not cv2.imwrite(str(preview), dpanel):
                    raise OSError(f'Could not save {preview}')
                depths[name] = {
                    'path': str(depth_path), 'preview': str(preview), 'units': 'metres',
                    'shape': list(depth.shape), 'valid_fraction': float(valid.mean()),
                    'p10_p50_p90_m': np.percentile(depth[valid], [10, 50, 90]).tolist() if valid.any() else None,
                    **metadata,
                }
            else:
                dpanel = np.full((480, 640, 3), 35, np.uint8)
                cv2.putText(dpanel, name + ' | RGB only', (25, 180),
                            cv2.FONT_HERSHEY_SIMPLEX, .85, (255, 255, 255), 2)
                cv2.putText(dpanel, 'No measured depth sensor', (25, 230),
                            cv2.FONT_HERSHEY_SIMPLEX, .7, (190, 190, 190), 1)
            depth_panels.append(dpanel)
        for name, error in errors.items():
            capabilities[name] = {'rgb': False, 'measured_depth': False, 'error': error}
            dpanel = np.full((480, 640, 3), 35, np.uint8)
            for i, text in enumerate([name, 'Depth stream not received', str(error)[:65]]):
                cv2.putText(dpanel, text, (20, 170 + 40 * i), cv2.FONT_HERSHEY_SIMPLEX,
                            .6, (240, 240, 240), 1)
            depth_panels.append(dpanel)
        panel = np.full((480, 640, 3), 25, np.uint8)
        lines = ['SO101 measured state', f'STOP: {state["stopped"]}',
                 f'Camera receipt skew: {skew * 1000:.1f} ms']
        lines += [f'{n}: {v:.2f} {"%" if n == "gripper" else "deg"}'
                  for n, v in state['position'].items()]
        lines += ['Object grasp/lift: requires visual verification']
        for row, line in enumerate(lines):
            cv2.putText(panel, line, (15, 35 + row * 34), cv2.FONT_HERSHEY_SIMPLEX,
                        .57, (240, 240, 240), 1, cv2.LINE_AA)
        panels.append(panel)
        while len(panels) < 4 or len(panels) % 2:
            panels.append(np.zeros((480, 640, 3), np.uint8))
        mosaic = np.vstack([np.hstack(panels[i:i + 2]) for i in range(0, len(panels), 2)])
        mosaic_path = folder / 'overview.jpg'
        if not cv2.imwrite(str(mosaic_path), mosaic):
            raise OSError('Could not save observation overview')
        while len(depth_panels) % 2:
            depth_panels.append(np.zeros((480, 640, 3), np.uint8))
        depth_overview = folder / 'depth_overview.jpg'
        if not cv2.imwrite(str(depth_overview), np.vstack([
                np.hstack(depth_panels[i:i + 2]) for i in range(0, len(depth_panels), 2)])):
            raise OSError('Could not save depth overview')
        result = {'images': images, 'overview': str(mosaic_path), 'state': state,
                  'capture_s': time.monotonic() - began, 'frame_skew_s': skew,
                  'rgbd': bool(depths), 'depth': depths, 'depth_overview': str(depth_overview),
                  'stereo_pairs': stereo_pairs,
                  'camera_capabilities': capabilities,
                  'cross_camera_depth_registration': False,
                  'optional_camera_errors': errors}
        (folder / 'observation.json').write_text(json.dumps(result, indent=2))
        return result

    def close(self):
        for camera in self.cameras.values():
            camera.close()
        self.pool.shutdown(wait=True, cancel_futures=True)
