"""SAM on this machine: masks from a point or a box, for any agent that asks.

Runs in the hub's own environment (vision-env: CPU PyTorch and MobileSAM), apart
from the robot's, so installing a model never risks the arm's software. The caller
sends the image it is measuring, so the mask and the depth it is combined with
always come from the same frame. The image encoder is the slow part; its output is
kept for the last few images, so several prompts on one frame cost one encoding.

Point and box prompts only. A text prompt ("petri dish") needs a heavier model on a
GPU; hub/segment.py sends those to a SAM 3 server when one is configured.

    vision-env/bin/python hub/segmentd.py            # under the supervisor
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import time
from collections import OrderedDict
from pathlib import Path

import numpy as np
import zmq
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
WEIGHTS = ROOT / "models" / "mobile_sam.pt"
ENDPOINT = "tcp://127.0.0.1:5563"


class Segmenter:
    def __init__(self, weights: Path, cache_size: int = 4):
        import torch
        from mobile_sam import SamPredictor, sam_model_registry
        torch.set_num_threads(max(1, (torch.get_num_threads() or 4)))
        model = sam_model_registry["vit_t"](checkpoint=str(weights))
        model.eval()
        self.predictor = SamPredictor(model)
        self.cache: OrderedDict[str, dict] = OrderedDict()
        self.cache_size = cache_size

    def _encode(self, image: np.ndarray) -> tuple[str, float]:
        key = hashlib.sha1(image.tobytes()).hexdigest()
        if key in self.cache:
            self.cache.move_to_end(key)
            state = self.cache[key]
            self.predictor.features = state["features"]
            self.predictor.original_size = state["original_size"]
            self.predictor.input_size = state["input_size"]
            self.predictor.is_image_set = True
            return key, 0.0
        started = time.monotonic()
        self.predictor.set_image(image)
        self.cache[key] = {"features": self.predictor.features,
                           "original_size": self.predictor.original_size,
                           "input_size": self.predictor.input_size}
        while len(self.cache) > self.cache_size:
            self.cache.popitem(last=False)
        return key, (time.monotonic() - started) * 1000

    def segment(self, image: np.ndarray, points=None, labels=None, box=None,
                multimask: bool = True) -> dict:
        _, encode_ms = self._encode(image)
        started = time.monotonic()
        masks, scores, _ = self.predictor.predict(
            point_coords=np.asarray(points, dtype=np.float32) if points else None,
            point_labels=np.asarray(labels if labels else [1] * len(points), dtype=np.int32)
            if points else None,
            box=np.asarray(box, dtype=np.float32) if box else None,
            multimask_output=multimask)
        order = np.argsort(-scores)
        return {"masks": [masks[i] for i in order], "scores": [float(scores[i]) for i in order],
                "encode_ms": round(encode_ms, 1),
                "decode_ms": round((time.monotonic() - started) * 1000, 1)}


    # ---- appearance: one example of an object, found again anywhere -----------
    def _grid(self) -> tuple[np.ndarray, tuple[int, int]]:
        """The image embedding as (64, 64, 256), and the part that is real image."""
        features = self.predictor.features[0].permute(1, 2, 0).cpu().numpy()
        h, w = self.predictor.input_size
        return features, (int(np.ceil(h / 16)), int(np.ceil(w / 16)))

    def _pool(self, mask: np.ndarray) -> np.ndarray:
        """The mean embedding under a mask: the object's appearance, as 256 numbers."""
        import cv2
        features, (gh, gw) = self._grid()
        h, w = self.predictor.input_size
        resized = cv2.resize(mask.astype(np.float32), (w, h), interpolation=cv2.INTER_AREA)
        padded = np.zeros((1024, 1024), np.float32)
        padded[:h, :w] = resized
        weights = cv2.resize(padded, (64, 64), interpolation=cv2.INTER_AREA)
        if weights.sum() < 1e-6:
            raise ValueError("the mask is too small to describe")
        vector = (features * weights[..., None]).sum(axis=(0, 1)) / weights.sum()
        return vector / (np.linalg.norm(vector) + 1e-9)

    def describe(self, image: np.ndarray, mask: np.ndarray) -> list[float]:
        self._encode(image)
        return self._pool(mask).astype(float).round(6).tolist()

    def find(self, image: np.ndarray, exemplars: list[list[float]], candidates: int = 3) -> dict:
        """Find an object from its appearance alone, wherever it is in this image.

        The image embedding is compared, cell by cell, with the object's stored
        appearance; the best cells become point prompts for SAM, and each resulting
        mask is described and compared again, so the answer is checked on the whole
        object rather than on one 16-pixel cell. One example is enough (this is the
        idea behind PerSAM), and nothing about where the object was is used.
        """
        _, encode_ms = self._encode(image)
        features, (gh, gw) = self._grid()
        target = np.mean(np.asarray(exemplars, dtype=np.float32), axis=0)
        target /= np.linalg.norm(target) + 1e-9
        grid = features[:gh, :gw]
        norms = np.linalg.norm(grid, axis=2) + 1e-9
        similarity = (grid @ target) / norms
        oh, ow = self.predictor.original_size
        scale_y, scale_x = oh / self.predictor.input_size[0], ow / self.predictor.input_size[1]
        flat = np.argsort(-similarity.ravel())
        lowest = np.unravel_index(np.argmin(similarity), similarity.shape)
        negative = [(lowest[1] + 0.5) * 16 * scale_x, (lowest[0] + 0.5) * 16 * scale_y]
        tried, results = [], []
        for index in flat:
            if len(tried) >= candidates:
                break
            gy, gx = np.unravel_index(index, similarity.shape)
            if any(abs(gy - ty) <= 2 and abs(gx - tx) <= 2 for ty, tx in tried):
                continue                    # the same place again
            tried.append((gy, gx))
            point = [(gx + 0.5) * 16 * scale_x, (gy + 0.5) * 16 * scale_y]
            masks, scores, _ = self.predictor.predict(
                point_coords=np.asarray([point, negative], np.float32),
                point_labels=np.asarray([1, 0], np.int32), multimask_output=True)
            best = None
            for mask, score in zip(masks, scores):
                if mask.sum() < 30:
                    continue
                match = float(self._pool(mask) @ target)
                if best is None or match > best["match"]:
                    best = {"mask": mask, "sam_score": float(score), "match": match,
                            "point": [round(point[0], 1), round(point[1], 1)]}
            if best:
                results.append(best)
        results.sort(key=lambda r: -r["match"])
        return {"results": results, "encode_ms": round(encode_ms, 1),
                "peak_similarity": round(float(similarity.max()), 3)}


def encode_masks(masks: list[np.ndarray]) -> list[bytes]:
    out = []
    for mask in masks:
        buf = io.BytesIO()
        Image.fromarray(mask.astype(np.uint8) * 255).save(buf, "PNG", optimize=True)
        out.append(buf.getvalue())
    return out


def serve(endpoint: str) -> None:
    segmenter = Segmenter(WEIGHTS)
    socket = zmq.Context.instance().socket(zmq.REP)
    socket.bind(endpoint)
    print(json.dumps({"segmentd": "ready", "endpoint": endpoint, "model": "MobileSAM (CPU)"}),
          flush=True)
    while True:
        parts = socket.recv_multipart()
        try:
            request = json.loads(parts[0])
            image = np.asarray(Image.open(io.BytesIO(parts[1])).convert("RGB"))
            op = request.get("op", "segment")
            if op == "describe":
                mask = np.asarray(Image.open(io.BytesIO(parts[2]))) > 127
                socket.send_multipart([json.dumps({"ok": True, "feature": segmenter.describe(
                    image, mask)}).encode()])
                continue
            if op == "find":
                found = segmenter.find(image, request["exemplars"], int(request.get("candidates", 3)))
                header = {"ok": True, "encode_ms": found["encode_ms"],
                          "peak_similarity": found["peak_similarity"],
                          "results": [{k: r[k] for k in ("sam_score", "match", "point")}
                                      for r in found["results"]]}
                socket.send_multipart([json.dumps(header).encode(),
                                       *encode_masks([r["mask"] for r in found["results"]])])
                continue
            result = segmenter.segment(image, request.get("points"), request.get("labels"),
                                       request.get("box"), bool(request.get("multimask", True)))
            header = {"ok": True, "scores": result["scores"], "encode_ms": result["encode_ms"],
                      "decode_ms": result["decode_ms"], "model": "MobileSAM (CPU)",
                      "shape": list(image.shape[:2])}
            socket.send_multipart([json.dumps(header).encode(), *encode_masks(result["masks"])])
        except Exception as exc:                        # noqa: BLE001 - answer, keep serving
            socket.send_multipart([json.dumps({"ok": False,
                                               "error": f"{type(exc).__name__}: {exc}"}).encode()])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--endpoint", default=ENDPOINT)
    args = parser.parse_args()
    serve(args.endpoint)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
