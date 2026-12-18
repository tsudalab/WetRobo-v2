"""Masks for the analysis tools, from whichever SAM can serve the request.

Point and box prompts go to the hub's own MobileSAM (hub/segmentd.py, CPU, on this
machine). A text prompt needs SAM 3 on a GPU: if site/registry/vision.json names a SAM 3
server (the kit's protocol, e.g. sam3_server.py running on a GPU host and tunnelled
here), text goes there; otherwise the request is refused with what to do instead,
rather than quietly falling back to a guess.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
LOCAL_ENDPOINT = "tcp://127.0.0.1:5563"
CONFIG = ROOT / "site" / "registry" / "vision.json"


def ask(header: dict, *parts: bytes, timeout_ms: int = 30000, wait_s: float = 25.0) -> list[bytes]:
    """One request to the SAM service, waiting out a restart.

    The service reloads its model (about ten seconds) whenever the hub's code
    changes; a request that lands in that window should wait, not fail.
    """
    import time
    import zmq
    deadline = time.monotonic() + wait_s
    while True:
        socket = zmq.Context.instance().socket(zmq.REQ)
        socket.setsockopt(zmq.LINGER, 0)
        socket.setsockopt(zmq.RCVTIMEO, timeout_ms)
        socket.setsockopt(zmq.SNDTIMEO, timeout_ms)
        socket.connect(LOCAL_ENDPOINT)
        try:
            socket.send_multipart([json.dumps(header).encode(), *parts])
            return socket.recv_multipart()
        except zmq.Again:
            if time.monotonic() > deadline:
                raise RuntimeError("the hub's SAM service did not answer; is segmentd running "
                                   "under the supervisor?") from None
            time.sleep(2.0)
            timeout_ms = 15000
        finally:
            socket.close(linger=0)


def _jpeg(rgb: np.ndarray) -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, "JPEG", quality=92)
    return buf.getvalue()


def segment(rgb: np.ndarray, points: list | None = None, labels: list | None = None,
            box: list | None = None, multimask: bool = True, timeout_ms: int = 30000,
            part: bool = False) -> dict:
    """Masks (H x W bool, best first) for a point/box prompt on this image."""
    import zmq
    from PIL import Image
    if not points and not box:
        raise ValueError("give a point (points=[[u, v]]) or a box (box=[x0, y0, x1, y1])")
    parts = ask({"points": points, "labels": labels, "box": box, "multimask": multimask},
                _jpeg(rgb), timeout_ms=timeout_ms)
    header = json.loads(parts[0])
    if not header.get("ok"):
        raise RuntimeError(f"SAM failed: {header.get('error')}")
    masks = [np.asarray(Image.open(io.BytesIO(p))) > 127 for p in parts[1:]]
    scores = header["scores"]
    if part:
        # SAM offers a part, a larger part and the whole object for one point; the
        # best-scoring answer is usually the whole. For a cap on a flask, or a
        # gripper on an arm, take the smallest answer that is still an object.
        order = sorted((i for i, m in enumerate(masks) if m.sum() >= 50),
                       key=lambda i: masks[i].sum())
        masks, scores = [masks[i] for i in order], [scores[i] for i in order]
    return {"masks": masks, "scores": scores, "model": header["model"],
            "encode_ms": header["encode_ms"], "decode_ms": header["decode_ms"]}


def segment_text(rgb: np.ndarray, prompt: str, threshold: float = 0.25) -> dict:
    """Masks for a concept ("petri dish lid"), from any SAM 3 server someone has connected."""
    import sys
    import time
    from hub import textseg
    servers = textseg.live()
    if not servers:
        raise RuntimeError(
            "no SAM 3 server is connected. Point at the object instead (look, then "
            "locate with point=[u, v]) — or connect one: start_sam3_on_cluster with your "
            "cluster account, or run admin/sam3/sam3_server.py on a GPU and register_text_segmenter.")
    from hub.rt.sam_segmentation import SamSegmentationClient
    failures = []
    for server in servers:
        client = SamSegmentationClient(server["endpoint"], timeout_ms=15000)
        try:
            result = client.segment(rgb[:, :, ::-1].copy(), frame_id=int(time.time() * 1000),
                                    prompt=prompt, confidence_threshold=threshold)
        except Exception as exc:                        # noqa: BLE001 - try the next one
            failures.append(f"{server['endpoint']}: {type(exc).__name__}")
            continue
        finally:
            client.close()
        candidates = sorted(result.candidates, key=lambda c: -c.score)
        return {"masks": [c.mask.astype(bool) for c in candidates],
                "scores": [float(c.score) for c in candidates], "model": result.model,
                "server": server["endpoint"], "encode_ms": None,
                "decode_ms": round(result.inference_ms, 1)}
    raise RuntimeError("no connected SAM 3 server answered: " + "; ".join(failures))


def available() -> dict:
    """What can be asked for right now."""
    import zmq
    socket = zmq.Context.instance().socket(zmq.REQ)
    socket.setsockopt(zmq.LINGER, 0)
    socket.setsockopt(zmq.RCVTIMEO, 3000)
    socket.connect(LOCAL_ENDPOINT)
    local = True
    try:
        socket.send_multipart([b"{}", _jpeg(np.zeros((8, 8, 3), np.uint8))])
        socket.recv_multipart()
    except zmq.Again:
        local = False
    finally:
        socket.close(linger=0)
    from hub import textseg
    return {"point_and_box_prompts": local, "text_prompts": bool(textseg.live())}
