#!/usr/bin/env python3
"""SAM 3 text-prompt segmentation, served to the WetRobo hub. Runs on any GPU host.

Self-contained: it speaks the kit's segmentation protocol (version 1) without
needing the kit, so a member can copy this one file to their own GPU machine or a
cluster node. Set up the environment with setup_gpu.sh first.

    python sam3_server.py --endpoint tcp://0.0.0.0:5562
    python sam3_server.py --stub     # protocol test only: returns a box, NOT SAM 3
"""
from __future__ import annotations

import argparse
import json
import time

import numpy as np
import zmq

PROTOCOL_VERSION = 1


def decode_request(parts):
    import cv2
    metadata = json.loads(parts[0])
    if metadata.get("version") != PROTOCOL_VERSION:
        raise ValueError(f"unsupported protocol version {metadata.get('version')}")
    image = cv2.imdecode(np.frombuffer(parts[1], np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("invalid JPEG request image")
    return metadata, image


def encode_response(frame_id, source_timestamp, model, inference_ms, candidates):
    import cv2
    masks, described = [], []
    for mask, box, score in candidates:
        ok, png = cv2.imencode(".png", (np.asarray(mask, bool) * 255).astype(np.uint8))
        masks.append(png.tobytes())
        described.append({"box_xyxy": [float(v) for v in box], "score": float(score)})
    header = {"version": PROTOCOL_VERSION, "status": "ok", "frame_id": int(frame_id),
              "source_timestamp": float(source_timestamp), "model": model,
              "inference_ms": float(inference_ms), "candidates": described}
    return [json.dumps(header).encode(), *masks]


def encode_error(frame_id, message):
    return [json.dumps({"version": PROTOCOL_VERSION, "status": "error",
                        "frame_id": int(frame_id), "message": str(message)}).encode()]


class Sam3:
    name = "SAM 3"

    def __init__(self, checkpoint=None):
        import torch
        from PIL import Image
        from sam3.model_builder import build_sam3_image_model
        from sam3.model.sam3_image_processor import Sam3Processor
        self.torch, self.Image = torch, Image
        kwargs = {} if checkpoint is None else {"checkpoint_path": checkpoint}
        self.model = build_sam3_image_model(**kwargs).eval()
        self.processor = Sam3Processor(self.model)

    def segment(self, image_bgr, prompt, threshold):
        from contextlib import nullcontext
        autocast = (self.torch.autocast("cuda", dtype=self.torch.bfloat16)
                    if self.torch.cuda.is_available() else nullcontext())
        with self.torch.inference_mode(), autocast:
            state = self.processor.set_image(self.Image.fromarray(image_bgr[:, :, ::-1]))
            out = self.processor.set_text_prompt(state=state, prompt=prompt)
        if out.get("masks") is None:
            return []
        masks = out["masks"].detach().float().cpu().numpy()
        masks = masks[:, 0] if masks.ndim == 4 else masks
        boxes = out["boxes"].detach().float().cpu().numpy()
        scores = out["scores"].detach().float().cpu().numpy().reshape(-1)
        return [(m > 0.5, b, s) for m, b, s in zip(masks, boxes, scores) if s >= threshold]


class Stub:
    """For testing the wiring only. Says so in every answer."""
    name = "stub (not SAM 3 — protocol test only)"

    def segment(self, image_bgr, prompt, threshold):
        h, w = image_bgr.shape[:2]
        mask = np.zeros((h, w), bool)
        mask[h // 3:2 * h // 3, w // 3:2 * w // 3] = True
        return [(mask, [w // 3, h // 3, 2 * w // 3, 2 * h // 3], 0.5)]


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--endpoint", default="tcp://0.0.0.0:5562")
    parser.add_argument("--checkpoint", default=None)
    parser.add_argument("--stub", action="store_true")
    args = parser.parse_args()
    backend = Stub() if args.stub else Sam3(args.checkpoint)
    socket = zmq.Context.instance().socket(zmq.REP)
    socket.bind(args.endpoint)
    print(json.dumps({"sam3_server": "ready", "endpoint": args.endpoint, "model": backend.name}),
          flush=True)
    while True:
        parts = socket.recv_multipart()
        frame_id = -1
        try:
            meta, image = decode_request(parts)
            frame_id = int(meta.get("frame_id", -1))
            started = time.monotonic()
            found = backend.segment(image, str(meta.get("prompt", "object")),
                                    float(meta.get("confidence_threshold", 0.25)))
            socket.send_multipart(encode_response(frame_id, meta.get("timestamp", time.time()),
                                                  backend.name,
                                                  (time.monotonic() - started) * 1000, found))
        except Exception as exc:                        # noqa: BLE001
            socket.send_multipart(encode_error(frame_id, f"{type(exc).__name__}: {exc}"))


if __name__ == "__main__":
    main()
