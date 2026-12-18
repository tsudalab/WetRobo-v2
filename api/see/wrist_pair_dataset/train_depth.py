"""Teach the cheap wrist camera depth from the depth camera beside it: one training run and its honest score.

    python3 train_depth.py --pairs pairs.jsonl --data DIR [--data DIR2] --mounts MOUNTS.json --out OUT \
        [--holdout-from 144500] [--epochs 30]

Input: the pairs kept by record.py (`pairs.jsonl` and, in one or more folders, `<stem>.student.jpg` and
`<stem>.depth.png`), and the fitted mounts (labels.fit_mount). Only still pairs are used. The student's upright
picture is shrunk to 294 x 518 (a multiple of the backbone's 14 px patch) and the teacher's depth is carried into
that picture (labels.student_depth with the intrinsics scaled), so label and input share pixels.

Model: a DINOv2 ViT-S/14 backbone with its pretrained weights (timm) and a small convolutional head on four of
its layers that gives log depth; everything is trained, the backbone slowly. Loss: mean absolute error of log
depth where the label is between 6 cm and 80 cm.

Score, on pairs the training never saw - by default every pair recorded from `--holdout-from` on (a later
session at the same bench, not a random split: neighbouring frames of one hover are near copies) - against two
things that know nothing of the picture:
  * `view_prior`: at each pixel, the median of the training labels there. A wrist camera looks at the table
    from similar poses again and again, so this alone is a strong guess; a model that does not beat it has
    learned the view, not the scene.
  * `global_median`: one depth for everything.
Reported: median and mean absolute error in mm, the share of pixels within 5 and 10 mm, and the same by range.

What the score cannot say: the labels are the depth camera's, so where it is wrong (clear plastic: it reads the
table through a flask) the model is taught and scored on the wrong answer; and all pairs are from one bench.

Needs torch, timm and opencv (the bench PC has no torch: this runs on the cluster). The pure parts (the split,
the scaled mounts, the scores) are tested without torch in test_train_depth.py.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import labels  # noqa: E402
import record  # noqa: E402

SIZE = (294, 518)              # width, height of the network's input: 21 x 37 patches of 14 px
NEAR_M, FAR_M = 0.06, 0.80
RANGES_M = ((0.06, 0.15), (0.15, 0.25), (0.25, 0.40), (0.40, 0.80))
BACKBONE = "vit_small_patch14_dinov2.lvd142m"


def scaled_mounts(mounts: dict, full_size: tuple, size: tuple = SIZE) -> dict:
    """The mounts for the shrunk picture: focal length and centre scale with the picture, the pose does not."""
    sx, sy = size[0] / full_size[0], size[1] / full_size[1]
    k = mounts["student"]["intrinsics"]
    student = {**mounts["student"], "intrinsics": {"fx": k["fx"] * sx, "fy": k["fy"] * sy, "cx": k["cx"] * sx, "cy": k["cy"] * sy}}
    return {**mounts, "student": student}


def split(rows: list[dict], holdout_from: str) -> tuple[list[dict], list[dict]]:
    """(train, held out): still pairs only; held out is everything recorded from `holdout_from` (HHMMSS) on."""
    still = [r for r in rows if r.get("still")]
    return [r for r in still if r["stem"] < holdout_from], [r for r in still if r["stem"] >= holdout_from]


def valid(depth: np.ndarray) -> np.ndarray:
    return (depth > NEAR_M) & (depth < FAR_M)


def scores(predicted: np.ndarray, label: np.ndarray) -> dict:
    """Errors in mm over the labelled pixels of stacked maps (same shape), overall and by the label's range."""
    mask = valid(label)
    err = np.abs(predicted[mask] - label[mask]) * 1000.0
    out = {"pixels": int(mask.sum()), "median_mm": float(np.median(err)), "mean_mm": float(err.mean()),
           "within_5mm": float((err < 5).mean()), "within_10mm": float((err < 10).mean()), "by_range": {}}
    z = label[mask]
    for lo, hi in RANGES_M:
        part = err[(z >= lo) & (z < hi)]
        if len(part):
            out["by_range"][f"{lo:.2f}-{hi:.2f} m"] = {"share": float(len(part) / len(err)), "median_mm": float(np.median(part)),
                                                       "within_10mm": float((part < 10).mean())}
    return out


def view_prior(train_labels: np.ndarray) -> np.ndarray:
    """At each pixel the median of the training labels there (the global median where none ever had a label)."""
    stack = np.where(valid(train_labels), train_labels, np.nan)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)      # a pixel never labelled: all NaN there, filled below
        prior = np.nanmedian(stack, axis=0)
    return np.where(np.isfinite(prior), prior, np.nanmedian(stack)).astype(np.float32)


def find(folders: list[Path], name: str) -> Path | None:
    return next((f / name for f in folders if (f / name).is_file()), None)


def load(rows: list[dict], folders: list[Path], mounts: dict) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """(pictures uint8 N x H x W x 3, labels float32 N x H x W, stems) of the rows whose files are there."""
    from PIL import Image
    pictures, depths, stems, small = [], [], [], None
    for row in rows:
        s, d = find(folders, f"{row['stem']}.student.jpg"), find(folders, f"{row['stem']}.depth.png")
        if s is None or d is None or not row.get("teacher_intrinsics"):
            continue
        picture = labels.upright(Image.open(s).convert("RGB"), mounts["student"].get("upright_cw_deg", 0))
        small = small or scaled_mounts(mounts, picture.size)
        pictures.append(np.asarray(picture.resize(SIZE, Image.BILINEAR)))
        depths.append(labels.student_depth(record.read_depth_png(d), row["teacher_intrinsics"], small, SIZE))
        stems.append(row["stem"])
    return np.stack(pictures), np.stack(depths), stems


def build(pretrained: bool = True):
    import timm
    import torch
    from torch import nn

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.backbone = timm.create_model(BACKBONE, pretrained=pretrained, img_size=(SIZE[1], SIZE[0]), num_classes=0)
            c = self.backbone.embed_dim
            self.head = nn.Sequential(
                nn.Conv2d(4 * c, 256, 1), nn.GELU(),
                nn.Upsample(scale_factor=2, mode="bilinear", align_corners=False), nn.Conv2d(256, 128, 3, padding=1), nn.GELU(),
                nn.Upsample(scale_factor=2, mode="bilinear", align_corners=False), nn.Conv2d(128, 64, 3, padding=1), nn.GELU(),
                nn.Conv2d(64, 1, 1))
            self.register_buffer("mean", torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1))
            self.register_buffer("std", torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1))

        def forward(self, x):                              # x: B x 3 x H x W in 0..1 -> log depth B x H x W
            feats = self.backbone.forward_intermediates((x - self.mean) / self.std, indices=4, intermediates_only=True)
            y = self.head(torch.cat(feats, 1))
            y = nn.functional.interpolate(y, size=x.shape[-2:], mode="bilinear", align_corners=False)
            return y[:, 0] + np.log(0.25)                  # starts near 25 cm, the middle of what a wrist sees
    return Net()


def train(args) -> dict:
    import torch
    torch.manual_seed(0)
    np.random.seed(0)
    rows = [json.loads(line) for line in Path(args.pairs).read_text().splitlines() if line.strip()]
    mounts = json.loads(Path(args.mounts).read_text())
    folders = [Path(d) for d in args.data]
    tr_rows, ho_rows = split(rows, args.holdout_from)
    x_tr, y_tr, s_tr = load(tr_rows, folders, mounts)
    x_ho, y_ho, s_ho = load(ho_rows, folders, mounts)
    print(json.dumps({"train": len(s_tr), "held_out": len(s_ho), "of_still_rows": [len(tr_rows), len(ho_rows)],
                      "labelled_share": float(valid(y_tr).mean())}), flush=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    net = build().to(device)
    opt = torch.optim.AdamW([{"params": net.backbone.parameters(), "lr": args.lr_backbone},
                             {"params": net.head.parameters(), "lr": args.lr_head}], weight_decay=0.01)
    steps = args.epochs * max(1, len(s_tr) // args.batch)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=[args.lr_backbone, args.lr_head], total_steps=steps, pct_start=0.1)
    scaler = torch.amp.GradScaler(enabled=device == "cuda")
    xt, yt = torch.from_numpy(x_tr), torch.from_numpy(y_tr)

    def predict(x: np.ndarray) -> np.ndarray:
        net.eval()
        out = []
        with torch.no_grad():
            for i in range(0, len(x), args.batch):
                b = torch.from_numpy(x[i:i + args.batch]).to(device).permute(0, 3, 1, 2).float() / 255
                with torch.autocast(device, enabled=device == "cuda"):
                    out.append(torch.exp(net(b).float()).cpu().numpy())
        return np.concatenate(out)

    log, t0, step = [], time.time(), 0
    for epoch in range(args.epochs):
        net.train()
        order, total = torch.randperm(len(xt)), 0.0
        for i in range(0, len(order) - args.batch + 1, args.batch):
            idx = order[i:i + args.batch]
            b = xt[idx].to(device).permute(0, 3, 1, 2).float() / 255
            gain = 1 + 0.25 * (torch.rand(len(idx), 1, 1, 1, device=device) - 0.5)       # the room's light changes
            tint = 1 + 0.10 * (torch.rand(len(idx), 3, 1, 1, device=device) - 0.5)
            b = (b * gain * tint).clamp(0, 1)
            y = yt[idx].to(device)
            mask = (y > NEAR_M) & (y < FAR_M)
            with torch.autocast(device, enabled=device == "cuda"):
                loss = (net(b).float() - torch.log(y.clamp(min=1e-3)))[mask].abs().mean()
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            if step < steps - 1:
                sched.step()
            step += 1
            total += float(loss)
        row = {"epoch": epoch + 1, "loss": round(total / max(1, len(order) // args.batch), 4), "s": round(time.time() - t0)}
        if (epoch + 1) % 5 == 0 or epoch + 1 == args.epochs:
            row["held_out_median_mm"] = round(scores(predict(x_ho), y_ho)["median_mm"], 2) if len(s_ho) else None
        log.append(row)
        print(json.dumps(row), flush=True)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    p_ho = predict(x_ho)
    prior = view_prior(y_tr)
    result = {"train_pairs": len(s_tr), "held_out_pairs": len(s_ho), "holdout_from": args.holdout_from,
              "input_size": list(SIZE), "backbone": BACKBONE, "epochs": args.epochs, "device": device,
              "model": scores(p_ho, y_ho),
              "view_prior": scores(np.broadcast_to(prior, y_ho.shape), y_ho),
              "global_median": scores(np.full_like(y_ho, float(np.median(y_tr[valid(y_tr)]))), y_ho),
              "model_on_train": scores(predict(x_tr[:200]), y_tr[:200]), "log": log,
              "mount_fit": mounts["student"].get("fit")}
    (out / "metrics.json").write_text(json.dumps(result, indent=1))
    torch.save({"state": net.state_dict(), "size": SIZE, "backbone": BACKBONE}, out / "student_depth.pt")
    panels(x_ho, y_ho, p_ho, s_ho, out)
    print(json.dumps({k: result[k] for k in ("model", "view_prior", "global_median")}), flush=True)
    return result


def panels(x: np.ndarray, y: np.ndarray, p: np.ndarray, stems: list[str], out: Path, most: int = 12) -> None:
    """For the eye: picture | label | prediction | error (0-30 mm), for pairs spread over the held-out set."""
    from PIL import Image

    def colour(depth, lo=NEAR_M, hi=0.5):
        t = np.clip((depth - lo) / (hi - lo), 0, 1)
        return np.stack([255 * (1 - t), 255 * (1 - np.abs(2 * t - 1)), 255 * t], -1).astype(np.uint8)
    for i in np.linspace(0, len(stems) - 1, min(most, len(stems))).astype(int):
        mask = valid(y[i])
        lab = np.where(mask[..., None], colour(y[i]), 0).astype(np.uint8)
        err = np.clip(np.abs(p[i] - y[i]) / 0.03, 0, 1)
        err = np.where(mask[..., None], np.stack([255 * err, 255 * (1 - err), np.zeros_like(err)], -1), 0).astype(np.uint8)
        Image.fromarray(np.concatenate([x[i], lab, colour(p[i]), err], 1)).save(out / f"held_out_{stems[i]}.jpg", quality=85)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pairs", required=True)
    p.add_argument("--data", action="append", required=True)
    p.add_argument("--mounts", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--holdout-from", default="144500")
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--batch", type=int, default=16)
    p.add_argument("--lr-backbone", type=float, default=2e-5)
    p.add_argument("--lr-head", type=float, default=1e-3)
    train(p.parse_args(argv))
    return 0


if __name__ == "__main__":
    sys.exit(main())
