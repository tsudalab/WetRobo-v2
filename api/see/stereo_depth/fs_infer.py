"""Depth from a camera's left and right pictures with NVIDIA's FoundationStereo; runs on a GPU machine.

Operator, firstbench, 2026-12-16: "What software analyses the D405? I heard something of NVIDIA's is good" - and
"go ahead". The D405 computes its depth inside the camera by block matching, which looks through clear plastic
(28-52 mm off on a clear flask, see/bench_camera_accuracy). FoundationStereo (NVlabs, licence: research use only)
is a learned stereo matcher said to hold on clear, shiny and plain surfaces. This file is the GPU side: the bench
saves samples (stereo_depth/capture.py), this turns each into a depth picture.

    python fs_infer.py <samples_dir> [--repo ~/wetrobo/foundation_stereo/FoundationStereo] [--iters 32]

A sample is a folder holding left.png, right.png (rectified, same size) and stereo.json with "fx" (pixels) and
"baseline_m". Written beside them: depth_fs.npy (metres, float32, in the left picture; 0 where the right picture
does not see the point) and disparity_fs.npy. A sample that already has depth_fs.npy is skipped. The model is
loaded once for the whole folder.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np


def depth_from_disparity(disp: np.ndarray, fx: float, baseline_m: float) -> np.ndarray:
    """Metres in the left picture; 0 where the matched point would lie left of the right picture's edge."""
    xx = np.arange(disp.shape[1], dtype=np.float32)[None, :]
    ok = (disp > 0) & (xx - disp >= 0)
    depth = np.zeros_like(disp, dtype=np.float32)
    depth[ok] = fx * baseline_m / disp[ok]
    return depth


def load_model(repo: Path, ckpt: Path):
    import torch
    from omegaconf import OmegaConf
    sys.path.insert(0, str(repo))
    try:                                                 # the repo's Utils imports open3d for its viewer; a GPU node
        import open3d  # noqa: F401                      # without libGL cannot load it, and inference never uses it
    except Exception:
        import types
        sys.modules["open3d"] = types.ModuleType("open3d")
    from core.foundation_stereo import FoundationStereo
    cfg = OmegaConf.load(ckpt.parent / "cfg.yaml")
    if "vit_size" not in cfg:
        cfg["vit_size"] = "vitl"
    cfg["valid_iters"], cfg["hiera"] = 32, 0
    model = FoundationStereo(OmegaConf.create(cfg))
    model.load_state_dict(torch.load(ckpt, map_location="cpu", weights_only=False)["model"])
    return model.cuda().eval()


def disparity(model, left: np.ndarray, right: np.ndarray, iters: int) -> np.ndarray:
    import torch
    from core.utils.utils import InputPadder
    if left.ndim == 2:                                   # the D405's imagers give one channel
        left, right = (np.repeat(a[..., None], 3, axis=2) for a in (left, right))
    h, w = left.shape[:2]
    a = torch.as_tensor(left[..., :3]).cuda().float()[None].permute(0, 3, 1, 2)
    b = torch.as_tensor(right[..., :3]).cuda().float()[None].permute(0, 3, 1, 2)
    padder = InputPadder(a.shape, divis_by=32, force_square=False)
    a, b = padder.pad(a, b)
    with torch.no_grad(), torch.cuda.amp.autocast(True):
        d = model.forward(a, b, iters=iters, test_mode=True)
    return padder.unpad(d.float()).data.cpu().numpy().reshape(h, w)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("samples", type=Path)
    p.add_argument("--repo", type=Path, default=Path.home() / "wetrobo/foundation_stereo/FoundationStereo")
    p.add_argument("--ckpt", type=Path, help="default: <repo>/pretrained_models/23-51-11/model_best_bp2.pth")
    p.add_argument("--iters", type=int, default=32)
    a = p.parse_args(argv)
    import imageio.v2 as imageio
    todo = sorted(d for d in a.samples.rglob("stereo.json") if not (d.parent / "depth_fs.npy").exists())
    print(len(todo), "samples to do", flush=True)
    if not todo:
        return 0
    model = load_model(a.repo, a.ckpt or a.repo / "pretrained_models/23-51-11/model_best_bp2.pth")
    for meta_path in todo:
        d, meta, t0 = meta_path.parent, json.loads(meta_path.read_text()), time.time()
        disp = disparity(model, imageio.imread(d / "left.png"), imageio.imread(d / "right.png"), a.iters)
        np.save(d / "disparity_fs.npy", disp.astype(np.float32))
        np.save(d / "depth_fs.npy", depth_from_disparity(disp, float(meta["fx"]), float(meta["baseline_m"])))
        print(d.name, f"{time.time() - t0:.2f} s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
