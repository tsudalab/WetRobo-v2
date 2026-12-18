"""Offline diagnostics for bench-camera-accuracy. Reuse tip_in_cameras.project and rack_holes.follow.
Unlike saved-rgbd-correspondence-review, compare surveyed pixels, touch projections, repeat hashes
and before/after landmark displacement, without changing any camera registration.
"""

import hashlib

from geometry import camera, proj
from score import register, rgb
from study import Path, cv2, dump, np, read, sys, tic, vision


def landmarks(run, cfg, out):
    """A review sheet at common scale within each column, using the original burst seeds."""
    modes = ["front", "side", "orbbec", "far", "near", "module", "other"]
    labels = ["Front", "Side", "Orbbec", "D405 far", "D405 near", "Module2", "Stereo 2"]
    cells = []
    for t, s in cfg.items():
        row = []
        for mode in modes:
            cell = np.full((158, 166, 3), 32, np.uint8)
            if mode in s["views"]:
                d, uv = s["views"][mode]
                name = mode if mode in modes[:3] else ("module2" if mode == "module" else "d405")
                im = rgb(run / d / (name + "0.png"))
                w = dict(module=330, near=140, far=104, other=118).get(mode, 74)
                patch = cv2.getRectSubPix(im, (w, w), tuple(map(float, uv)))
                cell[2:156, 6:160] = cv2.resize(patch, (154, 154))
                for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                    cv2.line(cell, (83 + dx * 6, 79 + dy * 6), (83 + dx * 16, 79 + dy * 16), (255, 72, 0), 2)
            else:
                cv2.putText(cell, "unresolved", (20, 85), 0, 0.63, (215, 215, 215), 1, cv2.LINE_AA)
            row.append(cell)
        lab = np.full((158, 85, 3), 32, np.uint8)
        cv2.putText(lab, t, (8, 87), 0, 0.68, (255, 255, 255), 1, cv2.LINE_AA)
        cells.append(np.hstack([lab, *row]))
    title = np.full((44, cells[0].shape[1], 3), 32, np.uint8)
    for j, label in enumerate(labels):
        cv2.putText(title, label, (103 + 166 * j, 30), 0, 0.66, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.imwrite(str(out / "landmarks.jpg"), cv2.cvtColor(np.vstack([title, *cells]), cv2.COLOR_RGB2BGR))


def audit(run, out):
    data = read(out / "measurements.json")
    cfg = read(out / "selections.json")
    landmarks(run, cfg, out)
    arm = read(run / "fixed" / "pose.json")["arm"]
    fits = {"d405": read(run / "handeye.json")["summary"], "module2": {"rms_px": read(run / "module.json")["rms_px"]}}
    info = {"arms": {arm: fits}}
    for name, t in cfg.items():
        x = data["references"][name]["mean"]
        first = data["views"][name][0]
        table = {}
        for mode, v in first.items():
            d = run / v["session"]
            c = v["camera"]
            frames = [d / (c + str(i) + ".png") for i in range(5)]
            ids = [hashlib.sha256(p.read_bytes()).hexdigest() for p in frames]
            mat = (
                read(run / ("module.json" if c == "module2" else "handeye.json")) if c in ["d405", "module2"] else None
            )
            cam = camera(d, c, X=mat)
            m = read(d / "result.json")
            p = read(d / "pose.json")
            q = read(d / "end.json")
            im = rgb(frames[0])
            uv = np.array(v["uv"])
            table[mode] = dict(
                pixel=uv,
                reprojected=proj(cam, x),
                distance_px=np.linalg.norm(proj(cam, x) - uv),
                above_mm=cam[0][2, 3] - x[2],
                approach_s=m["seconds"],
                unique=len(set(ids)),
                min_ncc=min(z[mode]["ncc"] for z in data["views"][name]),
                drift_tip_mm=np.linalg.norm(np.array(p["tip"]) - q["tip"]),
                hashes=ids,
            )
            if mode in ["side", "front", "orbbec"] and (run / "fold" / (c + "0.png")).exists():
                after = rgb(run / "fold" / (c + "0.png"))
                mark, score = register(im, after, uv, r=17, search=14)
                table[mode].update(final_delta_px=mark - uv, final_ncc=score)
            if mode == "far":
                coarse = [r["xyz"] for r in data["rows"] if r["target"] == name and r["method"] == "a"]
                table[mode]["coarse_uv"] = [proj(cam, y) for y in coarse]
        info[name] = table
        print(
            name,
            "standoff",
            *[round(table[k]["above_mm"], 1) for k in ["far", "near"]],
            "projected residuals",
            *[round(table[k]["distance_px"], 1) for k in table],
            "side shift",
            np.round(table["side"].get("final_delta_px"), 2) if "final_delta_px" in table["side"] else None,
            "unique",
            min(r["unique"] for r in table.values()),
            "coarse",
            np.round(table["far"]["coarse_uv"][0], 1),
        )
    for c in ["front", "side", "orbbec"]:
        f = camera(run / "fixed", c)
        cal = read(vision.calibration_path(c, arm))
        errors = []
        for entry in cal["samples"]:
            if entry.get("used"):
                T = read(run / "fixed" / (c + "0.json"))["T"]
                errors.append(np.linalg.norm(tic.project(T, f[1], entry["robot_m"]) - entry["marked_px"]))
        print(c, "old used samples reprojection rms", np.mean(np.square(errors)) ** 0.5)
        info[c] = dict(date=cal["created"], calibration_replay_error_px=errors)
    dump(out / "audit.json", info)


if __name__ == "__main__":
    audit(*map(Path, sys.argv[1:]))
