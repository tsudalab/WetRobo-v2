"""FoundationStereo kept loaded on a GPU node and asked over HTTP: one pair of pictures in, one depth picture out.

Operator, firstbench, 2026-12-16: if its accuracy is good, the arm could move once and grasp. A batch job per picture
takes a minute; a grasp needs the answer in seconds, so the model stays loaded (about 4 s a pair at 640 x 480 on an
RTX 6000 Ada, less with fewer iterations).

    python fs_server.py --port 8791 [--repo ~/wetrobo/foundation_stereo/FoundationStereo]

    POST /depth    body: an .npz with left, right (uint8, H x W or H x W x 3), fx, baseline_m, optional iters
                   answer: an .npy, float32 metres in the left picture, 0 where the right picture cannot see
    GET  /health   {"ok": true, "model": ..., "served": n}

It writes "<host> <port>" to --endpoint-file when it is ready (the bench's tunnel reads it).
"""
import argparse
import io
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

import fs_infer

STATE = {"model": None, "served": 0, "name": ""}
LOCK = threading.Lock()                                  # one pair on the GPU at a time


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, kind: str):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, json.dumps({"ok": STATE["model"] is not None, "model": STATE["name"],
                                    "served": STATE["served"]}).encode(), "application/json")

    def do_POST(self):
        try:
            got = np.load(io.BytesIO(self.rfile.read(int(self.headers["Content-Length"]))))
            t0 = time.time()
            with LOCK:
                disp = fs_infer.disparity(STATE["model"], got["left"], got["right"],
                                          int(got["iters"]) if "iters" in got else 32)
            depth = fs_infer.depth_from_disparity(disp, float(got["fx"]), float(got["baseline_m"]))
            out = io.BytesIO()
            np.save(out, depth)
            STATE["served"] += 1
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("X-Seconds", f"{time.time() - t0:.2f}")
            self.send_header("Content-Length", str(out.getbuffer().nbytes))
            self.end_headers()
            self.wfile.write(out.getvalue())
        except Exception as exc:                         # noqa: BLE001 - the caller reads why
            self._send(500, json.dumps({"error": repr(exc)[:300]}).encode(), "application/json")

    def log_message(self, *a):
        pass


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--port", type=int, default=8791)
    p.add_argument("--repo", type=Path, default=Path.home() / "wetrobo/foundation_stereo/FoundationStereo")
    p.add_argument("--ckpt", type=Path)
    p.add_argument("--endpoint-file", type=Path)
    a = p.parse_args(argv)
    ckpt = a.ckpt or a.repo / "pretrained_models/23-51-11/model_best_bp2.pth"
    STATE["model"], STATE["name"] = fs_infer.load_model(a.repo, ckpt), f"FoundationStereo {ckpt.parent.name}"
    fs_infer.disparity(STATE["model"], np.zeros((480, 640), np.uint8), np.zeros((480, 640), np.uint8), 4)   # warm
    server = ThreadingHTTPServer(("0.0.0.0", a.port), Handler)
    if a.endpoint_file:
        a.endpoint_file.write_text(f"{socket.gethostname()} {a.port}\n")
    print("ready", socket.gethostname(), a.port, flush=True)
    server.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
