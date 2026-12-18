"""The teacher's depth carried into the student's picture: what the cheap camera is to learn, pixel by pixel.

The two cameras sit on the same wrist a few centimetres apart, so a pair's depth (in the teacher's picture) is not
yet a label for the student's pixels. Both cameras' places on the flange are fixed, so one transform carries every
depth point over, whatever the arm does:

    student_point = inv(T_flange_student) @ T_flange_teacher @ teacher_point

    python3 api/see/wrist_pair_dataset/labels.py <pairs folder of a day> <stem> --mounts MOUNTS.json --out NEW_DIR

MOUNTS.json: {"teacher": {"T_flange_camera": 4x4, translation in mm}, "student": {"T_flange_camera": 4x4 in mm,
"intrinsics": {fx, fy, cx, cy}, "upright_cw_deg": 90}} - on firstbench, arm4: the D405's hand-eye and the module's
fit from see/bench_camera_accuracy/results (handeye.json and module.json; `mounts_from_accuracy_results` builds
the file from them). The student's fit there is 8.6 px RMS: good for a first look, to be refitted before training.

`fit_mount` finds the student's place and lens against the teacher from the pairs themselves (matched features
with the teacher's depth), which is what to use: the two separate grid fits together missed by a median 29 px.

`student_depth` gives the depth along the student's optical axis in the student's upright picture (0 = no label):
each teacher pixel with depth is carried over and the nearest one kept where several land on one pixel; a point
seen by the teacher but hidden from the student behind something nearer is not caught (the two views are close;
at 10 cm range a few centimetres of parallax do hide things). `overlay` draws it over the student's picture, for
the eye: edges of the depth must lie on edges of the picture, or the mounts are wrong.

Not a label where the teacher is wrong: depth through clear plastic (see SKILL.md).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import record  # noqa: E402


def mounts_from_accuracy_results(results: Path) -> dict:
    """The mounts file's content from see/bench_camera_accuracy/results (handeye.json, module.json)."""
    eye, module = json.loads((results / "handeye.json").read_text()), json.loads((results / "module.json").read_text())
    return {"teacher": {"T_flange_camera": eye["T"]},
            "student": {"T_flange_camera": module["T"], "intrinsics": module["intr"],
                        "upright_cw_deg": 90 if module.get("orientation") == "upright" else 0,
                        "fit_rms_px": module.get("rms_px")}}


def _metres(T) -> np.ndarray:
    T = np.array(T, float)
    T[:3, 3] /= 1000.0
    return T


def student_from_teacher(mounts: dict) -> np.ndarray:
    """The 4x4 (metres) that carries a point of the teacher's frame into the student's: given directly
    ("T_student_teacher_m", as fit_mount writes it), else through the two cameras' places on the flange."""
    direct = mounts["student"].get("T_student_teacher_m")
    if direct is not None:
        return np.array(direct, float)
    return np.linalg.inv(_metres(mounts["student"]["T_flange_camera"])) @ _metres(mounts["teacher"]["T_flange_camera"])


def student_depth(depth_m: np.ndarray, teacher_intr: dict, mounts: dict, student_size: tuple) -> np.ndarray:
    """Depth (m, along the student's axis) on the student's upright picture of size (width, height); 0 = none."""
    v, u = np.nonzero(depth_m > 0)
    z = depth_m[v, u].astype(np.float64)
    pts = np.stack([(u - teacher_intr["cx"]) / teacher_intr["fx"] * z, (v - teacher_intr["cy"]) / teacher_intr["fy"] * z,
                    z, np.ones_like(z)])
    T = student_from_teacher(mounts)
    x, y, zs = (T @ pts)[:3]
    k = mounts["student"]["intrinsics"]
    w, h = student_size
    front = zs > 0.02
    xn, yn, zs = x[front] / zs[front], y[front] / zs[front], zs[front]
    k1 = float(mounts["student"].get("k1") or 0.0)         # one radial term of the lens, where the fit gave one
    if k1:
        scale = 1.0 + k1 * (xn * xn + yn * yn)
        xn, yn = xn * scale, yn * scale
    us = np.rint(k["fx"] * xn + k["cx"]).astype(int)
    vs = np.rint(k["fy"] * yn + k["cy"]).astype(int)
    inside = (us >= 0) & (us < w) & (vs >= 0) & (vs < h)
    us, vs, zs = us[inside], vs[inside], zs[inside]
    out = np.full((h, w), np.inf)
    np.minimum.at(out, (vs, us), zs)                      # the nearest of the points that land on one pixel
    out[~np.isfinite(out)] = 0.0
    return out.astype(np.float32)


def upright(picture, cw_deg: int):
    from PIL import Image
    turn = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}.get(int(cw_deg))
    return picture.transpose(turn) if turn else picture


def label(day: Path, stem: str, mounts: dict):
    """(student's upright picture, its depth label) for one pair."""
    from PIL import Image
    row = next(r for r in map(json.loads, (day / "pairs.jsonl").read_text().splitlines()) if r["stem"] == stem)
    picture = upright(Image.open(day / f"{stem}.student.jpg").convert("RGB"), mounts["student"].get("upright_cw_deg", 0))
    depth = record.read_depth_png(day / f"{stem}.depth.png")
    return picture, student_depth(depth, row["teacher_intrinsics"], mounts, picture.size)


def overlay(picture, depth: np.ndarray, near_m: float = 0.05, far_m: float = 0.45, dot: int = 2):
    """The label drawn over the picture: near red, far blue; where there is no label the picture shows through."""
    from PIL import Image
    rgb = np.asarray(picture).astype(np.float32)
    has = depth > 0
    t = np.clip((depth - near_m) / (far_m - near_m), 0, 1)
    colour = np.stack([255 * (1 - t), 255 * (1 - np.abs(2 * t - 1)), 255 * t], -1)
    if dot > 1:                                           # the label is sparse in the larger picture: thicken it
        from PIL import ImageFilter
        grown = np.asarray(Image.fromarray((has * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * dot - 1))) > 0
        for c in range(3):
            colour[..., c] = np.asarray(Image.fromarray(colour[..., c].astype(np.uint8) * has).filter(
                ImageFilter.MaxFilter(2 * dot - 1)))
        has = grown
    rgb[has] = 0.45 * rgb[has] + 0.55 * colour[has]
    return Image.fromarray(rgb.astype(np.uint8))


def fit_mount(day: Path, guess: dict, most: int = 80, ratio: float = 0.7) -> dict:
    """The student's place and lens against the teacher, from the pairs themselves: nothing is put on the table.

    Features (SIFT) are matched between the two pictures of still pairs; a match whose teacher pixel has depth is a
    3D point in the teacher's frame seen at a pixel of the student. Both cameras are fixed on one flange, so every
    pair shares one pose: all matches are pooled, the wrong ones dropped by PnP with RANSAC from `guess`, and the
    focal length, centre, one radial term and the pose refined on three quarters of the rest, judged on the last
    quarter. Returns a mounts dict for student_depth, with the numbers of the fit.

    firstbench, arm4, 2026-12-16 (69 still pairs of the morning, 768 matches, 256 kept): 2.9 px fitted, 3.3 px held
    out, where the mounts taken from the two separate grid fits missed by a median 29 px."""
    import cv2
    rows = [r for r in map(json.loads, (day / "pairs.jsonl").read_text().splitlines())
            if r["still"] and (day / f"{r['stem']}.student.jpg").is_file() and (day / f"{r['stem']}.depth.png").is_file()]
    turn = {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_COUNTERCLOCKWISE}.get(
        int(guess["student"].get("upright_cw_deg", 0)))
    sift, matcher, obj, img, size = cv2.SIFT_create(4000), cv2.BFMatcher(), [], [], None
    for row in rows[::max(1, len(rows) // most)]:
        stem, k = row["stem"], row["teacher_intrinsics"]
        teacher = cv2.imread(str(day / f"{stem}.teacher.jpg"), 0)
        student = cv2.imread(str(day / f"{stem}.student.jpg"), 0)
        student = cv2.rotate(student, turn) if turn is not None else student
        size = student.shape[::-1]
        small = cv2.resize(student, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)   # nearer the teacher's scale
        kt, dt = sift.detectAndCompute(teacher, None)
        ks, ds = sift.detectAndCompute(small, None)
        if dt is None or ds is None or len(kt) < 20 or len(ks) < 20:
            continue
        depth = record.read_depth_png(day / f"{stem}.depth.png")
        for pair in matcher.knnMatch(ds, dt, k=2):
            if len(pair) < 2 or pair[0].distance >= ratio * pair[1].distance:
                continue
            u, v = kt[pair[0].trainIdx].pt
            iu, iv = int(round(u)), int(round(v))
            z = float(depth[iv, iu]) if 0 <= iv < depth.shape[0] and 0 <= iu < depth.shape[1] else 0.0
            if 0.06 < z < 1.0:
                obj.append([(u - k["cx"]) / k["fx"] * z, (v - k["cy"]) / k["fy"] * z, z])
                img.append([2 * ks[pair[0].queryIdx].pt[0], 2 * ks[pair[0].queryIdx].pt[1]])
    obj, img = np.array(obj, np.float64), np.array(img, np.float64)
    k = guess["student"]["intrinsics"]
    K0 = np.array([[k["fx"], 0, k["cx"]], [0, k["fy"], k["cy"]], [0, 0, 1.0]])
    T0 = student_from_teacher(guess)
    r0, _ = cv2.Rodrigues(T0[:3, :3])
    _, rvec, tvec, inl = cv2.solvePnPRansac(obj, img, K0, None, rvec=r0, tvec=T0[:3, 3].reshape(3, 1).copy(),
                                            useExtrinsicGuess=True, reprojectionError=6.0, iterationsCount=5000,
                                            confidence=0.999)
    inl = np.random.default_rng(0).permutation(inl.ravel())
    held, fit = inl[::4], np.setdiff1d(inl, inl[::4])
    flags = (cv2.CALIB_USE_INTRINSIC_GUESS | cv2.CALIB_FIX_ASPECT_RATIO | cv2.CALIB_ZERO_TANGENT_DIST
             | cv2.CALIB_FIX_K2 | cv2.CALIB_FIX_K3)
    rms, K, dist, rv, tv = cv2.calibrateCamera([obj[fit].astype(np.float32)], [img[fit].astype(np.float32)], size,
                                               K0.copy(), None, flags=flags)
    seen, _ = cv2.projectPoints(obj[held], rv[0], tv[0], K, dist)
    held_rms = float(np.sqrt((np.linalg.norm(seen.reshape(-1, 2) - img[held], axis=1) ** 2).mean()))
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = cv2.Rodrigues(rv[0])[0], tv[0].ravel()
    return {"teacher": guess["teacher"],
            "student": {"T_student_teacher_m": T.tolist(), "k1": float(dist.ravel()[0]),
                        "intrinsics": {"fx": float(K[0, 0]), "fy": float(K[1, 1]), "cx": float(K[0, 2]), "cy": float(K[1, 2])},
                        "upright_cw_deg": guess["student"].get("upright_cw_deg", 0),
                        "fit": {"pairs": len(rows[::max(1, len(rows) // most)]), "matches": int(len(obj)),
                                "kept": int(len(inl)), "fit_rms_px": float(rms), "held_out_rms_px": held_rms,
                                "from": str(day)}}}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("day", type=Path)
    p.add_argument("stem")
    p.add_argument("--mounts", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    picture, depth = label(a.day, a.stem, json.loads(a.mounts.read_text()))
    a.out.mkdir(parents=True, exist_ok=True)
    overlay(picture, depth).save(a.out / f"{a.stem}.overlay.jpg", quality=88)
    record.depth_png(depth).save(a.out / f"{a.stem}.student_depth.png")
    print(json.dumps({"stem": a.stem, "labelled_fraction": round(float((depth > 0).mean()), 4),
                      "overlay": str(a.out / f"{a.stem}.overlay.jpg")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
