"""Remote SAM segmentation protocol: requests, responses and the client the hub's text segmenters use
(hub/segment.py, hub/textseg.py).

The lid-mask geometry and enlarged-ROI helpers that came with it from the kit are the unit
api/see/sam-lid-geometry since 2026-12-11: a way of seeing, not the hub (docs/OPERATIONS.md, "What goes in hub/").
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Callable, Iterable

import cv2
import numpy as np


PROTOCOL_VERSION = 1


@dataclass(frozen=True)
class MaskCandidate:
    mask: np.ndarray
    box_xyxy: np.ndarray
    score: float


@dataclass(frozen=True)
class SegmentationResult:
    frame_id: int
    source_timestamp: float
    model: str
    inference_ms: float
    candidates: tuple[MaskCandidate, ...]


def encode_request(
    image_bgr: np.ndarray,
    *,
    frame_id: int,
    timestamp: float,
    prompt: str,
    confidence_threshold: float = 0.25,
    jpeg_quality: int = 90,
) -> list[bytes]:
    ok, jpeg = cv2.imencode(
        ".jpg", image_bgr, [cv2.IMWRITE_JPEG_QUALITY, int(jpeg_quality)]
    )
    if not ok:
        raise ValueError("could not JPEG-encode segmentation frame")
    metadata = {
        "version": PROTOCOL_VERSION,
        "frame_id": int(frame_id),
        "timestamp": float(timestamp),
        "prompt": str(prompt),
        "confidence_threshold": float(confidence_threshold),
    }
    return [json.dumps(metadata).encode("utf-8"), jpeg.tobytes()]


def decode_request(parts: list[bytes]) -> tuple[dict, np.ndarray]:
    if len(parts) != 2:
        raise ValueError(f"expected 2 request parts, got {len(parts)}")
    metadata = json.loads(parts[0])
    if metadata.get("version") != PROTOCOL_VERSION:
        raise ValueError(f"unsupported protocol version {metadata.get('version')}")
    image = cv2.imdecode(np.frombuffer(parts[1], np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("invalid JPEG request image")
    return metadata, image


def encode_response(
    *,
    frame_id: int,
    source_timestamp: float,
    model: str,
    inference_ms: float,
    candidates: Iterable[MaskCandidate],
) -> list[bytes]:
    encoded_masks = []
    candidate_metadata = []
    for candidate in candidates:
        mask_u8 = (np.asarray(candidate.mask, dtype=bool) * 255).astype(np.uint8)
        ok, png = cv2.imencode(".png", mask_u8)
        if not ok:
            raise ValueError("could not PNG-encode segmentation mask")
        encoded_masks.append(png.tobytes())
        candidate_metadata.append(
            {
                "box_xyxy": np.asarray(candidate.box_xyxy, dtype=float).tolist(),
                "score": float(candidate.score),
            }
        )
    metadata = {
        "version": PROTOCOL_VERSION,
        "status": "ok",
        "frame_id": int(frame_id),
        "source_timestamp": float(source_timestamp),
        "model": str(model),
        "inference_ms": float(inference_ms),
        "candidates": candidate_metadata,
    }
    return [json.dumps(metadata).encode("utf-8"), *encoded_masks]


def encode_error(frame_id: int, message: str) -> list[bytes]:
    metadata = {
        "version": PROTOCOL_VERSION,
        "status": "error",
        "frame_id": int(frame_id),
        "message": str(message),
    }
    return [json.dumps(metadata).encode("utf-8")]


def decode_response(parts: list[bytes]) -> SegmentationResult:
    if not parts:
        raise ValueError("empty segmentation response")
    metadata = json.loads(parts[0])
    if metadata.get("version") != PROTOCOL_VERSION:
        raise ValueError(f"unsupported protocol version {metadata.get('version')}")
    if metadata.get("status") != "ok":
        raise RuntimeError(metadata.get("message", "segmentation server error"))
    descriptions = metadata.get("candidates", [])
    if len(parts) != len(descriptions) + 1:
        raise ValueError("candidate metadata/mask count mismatch")
    candidates = []
    for description, encoded_mask in zip(descriptions, parts[1:]):
        mask = cv2.imdecode(
            np.frombuffer(encoded_mask, np.uint8), cv2.IMREAD_GRAYSCALE
        )
        if mask is None:
            raise ValueError("invalid PNG response mask")
        candidates.append(
            MaskCandidate(
                mask=mask > 0,
                box_xyxy=np.asarray(description["box_xyxy"], dtype=float),
                score=float(description["score"]),
            )
        )
    return SegmentationResult(
        frame_id=int(metadata["frame_id"]),
        source_timestamp=float(metadata["source_timestamp"]),
        model=str(metadata["model"]),
        inference_ms=float(metadata["inference_ms"]),
        candidates=tuple(candidates),
    )


class SamSegmentationClient:
    """Synchronous latest-frame client; callers decide when the robot may move."""

    def __init__(self, endpoint: str, timeout_ms: int = 5000):
        try:
            import zmq
        except ImportError as exc:  # pragma: no cover - environment diagnostic
            raise RuntimeError("pyzmq is required for SAM segmentation") from exc
        self._zmq = zmq
        self.context = zmq.Context.instance()
        self.socket = self.context.socket(zmq.REQ)
        self.socket.setsockopt(zmq.LINGER, 0)
        self.socket.setsockopt(zmq.RCVTIMEO, int(timeout_ms))
        self.socket.setsockopt(zmq.SNDTIMEO, int(timeout_ms))
        self.socket.connect(endpoint)
        self.last_frame_id = -1

    def close(self):
        self.socket.close(linger=0)

    def segment(
        self,
        image_bgr: np.ndarray,
        *,
        frame_id: int,
        timestamp: float | None = None,
        prompt: str = "petri dish lid",
        confidence_threshold: float = 0.25,
        jpeg_quality: int = 90,
        request_observer: (
            Callable[[tuple[bytes, ...]], None] | None
        ) = None,
    ) -> SegmentationResult:
        """Segment an image, optionally recording its exact wire request.

        ``request_observer`` is called synchronously with immutable copies of
        the multipart request after encoding and before the socket send.  If
        the observer raises, no request is sent.  This lets callers durably
        journal the exact JPEG and metadata even when send/receive later fails.
        """

        timestamp = time.time() if timestamp is None else float(timestamp)
        if frame_id <= self.last_frame_id:
            raise ValueError(
                f"frame_id must increase: {frame_id} <= {self.last_frame_id}"
            )
        request = tuple(
            bytes(part)
            for part in encode_request(
                image_bgr,
                frame_id=frame_id,
                timestamp=timestamp,
                prompt=prompt,
                confidence_threshold=confidence_threshold,
                jpeg_quality=jpeg_quality,
            )
        )
        if request_observer is not None:
            request_observer(request)
        self.socket.send_multipart(request)
        result = decode_response(self.socket.recv_multipart())
        if result.frame_id != frame_id:
            raise RuntimeError(
                f"stale segmentation response {result.frame_id}, expected {frame_id}"
            )
        self.last_frame_id = frame_id
        return result
