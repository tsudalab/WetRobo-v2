"""Camera ablation runner. Reuses find_api rack-holes, tip-in-cameras, multiview and touch-height.
Input tip coordinates are mm in a level basis from this arm profile. Evidence from each stop is separate.
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / "hub/motion.py").exists())
sys.path[:0] = [
    str(ROOT),
    str(ROOT / "api/see/rack-holes"),
    str(ROOT / "api/see/tip-in-cameras"),
    str(HERE.parents[2] / "contact/touch-height"),
    str(ROOT / "api/contact/touch-height"),
]
import rack_holes as rack
import tip_in_cameras as tic
import touch_height
from hub import multiview, vision
from hub.motion import SITE_IN_LINK6, Arm


def dump(p, d):
    Path(p).write_text(json.dumps(d, indent=2, default=lambda a: a.tolist() if hasattr(a, "tolist") else str(a)))


def read(p):
    return json.loads(Path(p).read_text())


def basis(name):
    up, h = rack.arm_table(name)
    y = np.cross(up, [1, 0, 0])
    y /= np.linalg.norm(y)
    return np.array([np.cross(y, up), y, up]), h


def pose(a):
    B, h = basis(a.name)
    tip, axis = tic.tip_of(a)
    site = a._fk_pose(a.q())
    T = np.eye(4)
    T[:3, :3] = B @ site.rotation().as_matrix() @ Rotation.from_euler("xyz", SITE_IN_LINK6).as_matrix().T
    T[:3, 3] = 1000 * (B @ a.ee() - [0, 0, h])
    return dict(
        arm=a.name,
        T=T,
        tip=1000 * (B @ tip - [0, 0, h]),
        axis=B @ axis,
        grip=a.gripper(),
        time=time.time(),
        B=B,
        table=h,
    )


def frames(cam, d, n, arm):
    for i in range(n):
        t = time.time()
        if cam == "module2":
            multiview.next_turn(cam, t)
            f = vision.rgb_snapshot(cam)
        else:
            f = tic.scene([cam], newer_than_s=t)[cam]
        if f.unix_s < t:
            raise RuntimeError(f"stale {cam}")
        info = read(vision.FRAMES / f"{cam}.json")
        cw = info["display_rotated_cw_deg"]
        raw = cv2.cvtColor(f.rgb, cv2.COLOR_RGB2BGR)
        base = d / f"{cam}{i}"
        cv2.imwrite(str(base) + ".png", np.rot90(raw, -cw // 90))
        if cam in ("orbbec", "d405"):
            np.save(str(base) + ".npy", f.depth)
        T = None
        if cam in ("orbbec", "front", "side"):
            T = rack.transform(cam, arm)
        dump(
            str(base) + ".json",
            dict(stamp=f.unix_s, wait_s=time.time() - t, cw=cw, shape=raw.shape, intr=info["intrinsics"], T=T),
        )


def at(a, d, cams, n):
    d.mkdir(parents=True, exist_ok=True)
    p = pose(a)
    dump(d / "pose.json", p)
    print(d, "tip", p["tip"].round(2), "axis", p["axis"].round(3), "grip", p["grip"], flush=True)
    with ThreadPoolExecutor(6) as pool:
        jobs = [pool.submit(frames, c, d, n, a.name) for c in cams]
        for job in jobs:
            job.result()
    dump(d / "end.json", pose(a))


def run(a, d, steps, dry):
    B, h = basis(a.name)
    length = a.profile["tool"]["jaw_tip_link6_m"][2]
    for s in steps:
        out = d / s["id"]
        out.mkdir(parents=True, exist_ok=False)
        p = pose(a)
        dump(out / "before.json", p)
        dump(out / "request.json", s)
        t = time.time()
        r = {}
        if "tip" in s:
            axis = B.T @ np.asarray(s.get("axis", [0, 0, -1.0]), float)
            axis /= np.linalg.norm(axis)
            goal = B.T @ (np.asarray(s["tip"]) / 1000 + [0, 0, h]) - axis * length
            plan = a.plan_path([goal], tool_axes=[axis])
            dump(out / "plan.json", plan)
            if dry:
                print(s["id"], plan["valid"], str(plan["stages"][-1])[:470])
                continue
            r = a.move_path([goal], tool_axes=[axis], duration_s=s.get("seconds", 4))
        elif dry:
            continue
        elif s.get("action") == "home":
            r = a.go_home()
        elif s.get("action") == "park":
            r = a.park()
        elif "touch_mm" in s:
            # Arm.watching otherwise stands the early stop aside. Preserve the native measured rise vector.
            from hub.rt.firm_contact import RISE_NM

            rise = (a.profile.get("torque_model") or {}).get("firm_rise_Nm")
            with a.pressing(rise_Nm=RISE_NM if rise is None else [np.inf if v is None else v for v in rise]):
                r = touch_height.measure(
                    a, s["touch_mm"] / 1000, clear_m=s.get("clear_mm", 20) / 1000, clear_on_miss=True
                )
        dump(out / "result.json", dict(seconds=time.time() - t, result=r))
        print(
            {
                k: v
                for k, v in r.items()
                if k
                in [
                    "reached",
                    "contacts",
                    "stopped",
                    "touch",
                    "touched",
                    "cleared_mm",
                    "clear_failed",
                    "note",
                    "arm_stopped_itself",
                    "stopped_by_contact",
                    "tool_axis_error_deg",
                ]
            },
            flush=True,
        )
        if "touch_mm" in s and r.get("motion_log"):
            contact_samples(a, out)
        if r:
            time.sleep(2)
        default_cams = ["d405", "side"] if "touch_mm" in s else ["d405"]
        at(a, out, s.get("cams", default_cams), s.get("n", 1))
        if "surface_mm" in s:
            from geometry import check_under

            check_under(d, s["id"], s["surface_mm"])
        if (
            r.get("status") == "contact"
            or r.get("stopped")
            or r.get("stopped_by_contact")
            or r.get("contacts")
            or r.get("reached") is False
        ):
            break


def contact_samples(a, d):
    """Evaluate tic.tip_of on the measured joints near the touch onset, not the later backoff."""
    r = read(d / "result.json")["result"]
    rows = [json.loads(l) for l in Path(r["motion_log"]).read_text().splitlines()]
    rows = [row for row in rows if row["phase"] in ["pre_step", "step", "final_settle"] and "q" in row]
    if not rows:
        print(d, "No joint samples in descent log")
        return
    t0 = rows[0]["unix_s"]
    B, h = basis(a.name)
    trace = []
    for row in rows:
        fk = a._fk_pose(row["q"])
        R = fk.rotation().as_matrix() @ Rotation.from_euler("xyz", SITE_IN_LINK6).as_matrix().T
        proxy = SimpleNamespace(profile=a.profile, ee=lambda: fk.translation(), tool_axis=lambda: R[:, 2])
        tip, axis = tic.tip_of(proxy)
        trace.append([row["unix_s"] - t0, *(1000 * (B @ tip - [0, 0, h])), *(B @ axis)])
    when = (r.get("touch") or {}).get("after_s")
    minimum = min(trace, key=lambda v: v[3])[1:4]
    tip = None if when is None else min(trace, key=lambda v: abs(v[0] - when))[1:4]
    delta = np.subtract(tip if tip is not None else minimum, read(d / "before.json")["tip"])
    print(
        d,
        "onset" if tip is not None else "minimum only",
        "Δxyz mm",
        delta.round(2),
        "horizontal mm",
        round(np.linalg.norm(delta[:2]), 2),
    )
    dump(
        d / "contacts.json",
        dict(
            tip=tip,
            onset_s=when,
            minimum_tip_mm=minimum,
            delta_to_onset_or_minimum_mm=delta,
            trace=trace,
            torque=[row.get("torque_Nm") for row in rows],
        ),
    )


def preview(a, run, plans, points):
    """Project candidate views via native plan and the local fit, without issuing motion."""
    from geometry import matrix, pixels, rigid

    B, h = basis(a.name)
    for d in plans:
        plan = read(d / "plan.json")
        q = plan["stages"][-1]["q"]
        fk = a._fk_pose(q)
        T = rigid(
            B @ fk.rotation().as_matrix() @ Rotation.from_euler("xyz", SITE_IN_LINK6).as_matrix().T,
            1000 * (B @ fk.translation() - [0, 0, h]),
        )
        for cam in ["handeye", "module"]:
            F = read(run / (cam + ".json"))
            M = T @ F["T"]
            uv = pixels(np.array(list(points.values())), M, matrix(F["intr"]))
            print(
                d.name,
                cam,
                "cam",
                M[:3, 3].round().astype(int),
                [
                    (name, v.round().astype(int).tolist())
                    for name, v in zip(points, uv)
                    if -150 < v[0] < 900 and -250 < v[1] < 1400
                ],
            )


if __name__ == "__main__":
    if sys.argv[1:2] == ["trace"]:
        a = Arm(sys.argv[2])
        for f in sys.argv[3:]:
            contact_samples(a, Path(f))
    elif sys.argv[1:2] == ["preview"]:
        preview(Arm(sys.argv[2]), Path(sys.argv[3]), list(map(Path, sys.argv[5:])), read(sys.argv[4]))
    else:
        ap = argparse.ArgumentParser()
        ap.add_argument("arm")
        ap.add_argument("run", type=Path)
        ap.add_argument("steps")
        ap.add_argument("--dry-run", action="store_true")
        o = ap.parse_args()
        run(Arm(o.arm), o.run, json.loads(o.steps) if o.steps.startswith("[") else read(o.steps), o.dry_run)
