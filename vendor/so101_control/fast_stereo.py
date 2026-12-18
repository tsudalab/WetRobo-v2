"""Offline Fast-FoundationStereo inference on saved pairs; never controls hardware."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import cv2
import numpy as np


def metric_depth(disparity, fx, baseline, principal_offset=0):
    denominator = disparity - principal_offset
    valid = np.isfinite(denominator) & (denominator > 0)
    depth = np.full(disparity.shape, np.nan, np.float32)
    depth[valid] = fx * baseline / denominator[valid]
    return depth


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("/home/user/src/Fast-FoundationStereo"))
    parser.add_argument("--checkpoint", default="20-30-48")
    parser.add_argument("--observation", type=Path, help="Saved observation.json containing stereo_pairs")
    parser.add_argument("--demo", action="store_true", help="Use official demo, not live robot images")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scale", type=float, default=.5)
    parser.add_argument("--iters", type=int, default=4)
    parser.add_argument("--max-disp", type=int, default=192)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if bool(args.observation) == args.demo:
        parser.error("Choose --observation OR --demo")
    if not 0 < args.scale <= 1 or args.runs < 1:
        parser.error("Require 0 < scale <= 1 and runs >= 1")
    args.output.mkdir(parents=True, exist_ok=False)
    principal_offset = 0.
    native_depth = None
    stereo = None
    if args.demo:
        left_path, right_path = args.repo / "demo_data/left.png", args.repo / "demo_data/right.png"
        rows = (args.repo / "demo_data/K.txt").read_text().splitlines()
        K = np.asarray([float(x) for x in rows[0].split()]).reshape(3, 3)
        baseline = float(rows[1])
        source = "Official demo images; NOT the robot workbench"
    else:
        obs = json.loads(args.observation.read_text())
        stereo = obs["stereo_pairs"]["realsense"]
        left_path, right_path = Path(stereo["left_path"]), Path(stereo["right_path"])
        il, ir = stereo["intrinsics_left"], stereo["intrinsics_right"]
        if (any(abs(v) > 1e-6 for i in (il, ir) for v in i["coeffs"])
                or not np.allclose(stereo["left_to_right_rotation"], np.eye(3).ravel(), atol=1e-4)
                or abs(il["fy"] - ir["fy"]) > .01 or abs(il["fx"] - ir["fx"]) > .01
                or abs(il["cy"] - ir["cy"]) > .01
                or max(abs(x) for x in stereo["left_to_right_translation_m"][1:]) > 1e-4
                or stereo["left_to_right_translation_m"][0] >= 0):
            raise ValueError("Saved stereo pair needs rectification or left/right order correction")
        K = np.array([[il["fx"], 0, il["cx"]], [0, il["fy"], il["cy"]], [0, 0, 1.]])
        principal_offset = il["cx"] - ir["cx"]
        baseline = stereo["baseline_m"]
        nd = stereo["intrinsics_native_depth"]
        if all(abs(nd[k] - il[k]) < .01 for k in ("fx", "fy", "cx", "cy", "width", "height")):
            native_depth = np.load(stereo["native_depth_path"])
        source = "D405 saved synchronized stereo pair"
    left, right = cv2.imread(str(left_path)), cv2.imread(str(right_path))
    if left is None or right is None or left.shape != right.shape:
        raise ValueError("Missing or mismatched left/right images")
    orig_h, orig_w = left.shape[:2]
    size = (round(orig_w * args.scale), round(orig_h * args.scale))
    left, right = [cv2.resize(x, size, interpolation=cv2.INTER_AREA) for x in (left, right)]
    sx, sy = size[0] / orig_w, size[1] / orig_h
    K[0] *= sx
    K[1] *= sy
    principal_offset *= sx
    for name, frame in (("left", left), ("right", right)):
        cv2.imwrite(str(args.output / (name + "_input.png")), frame)

    # CPU eager mode avoids a costly compiler run. CUDA retains upstream optimization.
    import torch
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        os.environ["TORCH_COMPILE_DISABLE"] = "1"
        torch._dynamo.config.disable = True
    torch.set_num_threads(args.threads)
    sys.path.insert(0, str(args.repo))
    import core.foundation_stereo  # Register classes used in the official serialized checkpoint.
    from core.utils.utils import InputPadder
    weights = args.repo / "weights" / args.checkpoint / "model_best_bp2_serialize.pth"
    load_start = time.perf_counter()
    model = torch.load(weights, map_location="cpu", weights_only=False).float().eval().to(device)
    model.args.mixed_precision = device == "cuda"
    model.args.valid_iters = args.iters
    model.args.max_disp = args.max_disp
    load_s = time.perf_counter() - load_start
    images = [torch.from_numpy(cv2.cvtColor(x, cv2.COLOR_BGR2RGB).copy())
              .permute(2, 0, 1).unsqueeze(0).float().to(device) for x in (left, right)]
    padder = InputPadder(images[0].shape, divis_by=32, force_square=False)
    images = padder.pad(*images)
    durations = []
    with torch.inference_mode(), torch.amp.autocast(
            device_type=device, enabled=device == "cuda", dtype=torch.float16):
        for run in range(args.runs):
            if device == "cuda":
                torch.cuda.synchronize()
            start = time.perf_counter()
            pred = model.forward(*images, iters=args.iters, test_mode=True,
                                 optimize_build_volume="pytorch1")
            if device == "cuda":
                torch.cuda.synchronize()
            durations.append(time.perf_counter() - start)
            print(json.dumps({"run": run, "inference_s": durations[-1], "device": device}), flush=True)
    disparity = padder.unpad(pred.float()).cpu().numpy().reshape(size[1], size[0])
    depth = metric_depth(disparity, K[0, 0], baseline, principal_offset)
    xx = np.arange(size[0])[None, :]
    depth[xx - disparity < 0] = np.nan
    np.save(args.output / "disparity_px.npy", disparity)
    np.save(args.output / "estimated_depth_m.npy", depth)
    from depth_cameras import depth_panel, image_panel
    far = 2. if not args.demo else max(2., float(np.nanpercentile(depth, 90)))
    rgb_panel = image_panel(left)
    cv2.putText(rgb_panel, "Left image", (12, 25), cv2.FONT_HERSHEY_SIMPLEX, .7, (0, 255, 0), 2)
    panels = [rgb_panel, depth_panel(depth, "Fast-FoundationStereo ESTIMATE", far=far)]
    comparison = None
    if native_depth is not None:
        native = cv2.resize(native_depth, size, interpolation=cv2.INTER_NEAREST)
        panels.append(depth_panel(native, "D405 hardware depth", far=far))
        overlap = (native > .07) & (native < .5) & np.isfinite(depth) & (depth > 0)
        if overlap.any():
            delta = np.abs(depth[overlap] - native[overlap])
            comparison = {"note": "Agreement with D405, NOT ground-truth accuracy",
                          "overlap_pixels_7_to_50cm": int(overlap.sum()),
                          "median_absolute_difference_m": float(np.median(delta)),
                          "p90_absolute_difference_m": float(np.percentile(delta, 90))}
    preview = np.hstack(panels)
    header = np.zeros((65, preview.shape[1], 3), np.uint8)
    cv2.putText(header, source, (12, 25), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 1)
    cv2.putText(header, f"{device}; {size[0]}x{size[1]}; {args.iters} iterations; {durations[-1]:.3f}s",
                (12, 51), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 1)
    cv2.imwrite(str(args.output / "comparison.jpg"), np.vstack([header, preview]))
    result = {"source": source, "device": device, "torch": torch.__version__,
              "checkpoint": str(weights), "checkpoint_sha256": hashlib.sha256(weights.read_bytes()).hexdigest(),
              "input_paths": [str(left_path), str(right_path)], "input_size": size,
              "scale_xy": [sx, sy], "iterations": args.iters, "max_disp": args.max_disp, "load_s": load_s,
              "inference_s": durations, "first_run_is_cold": True, "baseline_m": baseline,
              "scaled_K": K.tolist(), "principal_offset_px": principal_offset,
              "comparison": comparison, "ground_truth_accuracy_measured": False,
              "robot_motion_commands": 0, "preview": str(args.output / "comparison.jpg")}
    (args.output / "result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
