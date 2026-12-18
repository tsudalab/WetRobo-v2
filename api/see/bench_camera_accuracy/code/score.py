"""Score saved multiview bursts. find_api returned multiview-snapshot, rack-holes and tip-in-cameras.
Use their captures, rack.follow for registration and tic.meet for reconstruction. No live commands.
"""

from functools import lru_cache

from geometry import camera, lattice, plane, proj, ray
from study import Path, cv2, dump, np, rack, read, sys, tic, time, vision


@lru_cache(24)
def rgb(path):
    return cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)


def register(a, b, seed, r=19, search=8):
    """Same patch picker everywhere, quadratic fit to the local peak along each axis."""
    result = rack.follow(a, seed, b, seed, patch_px=r, search_px=search)
    x, y = np.rint(seed).astype(int)
    i, j = map(int, result["uv"])

    def gray(im, x, y, k):
        return cv2.cvtColor(im[y - k : y + k + 1, x - k : x + k + 1], cv2.COLOR_RGB2GRAY)

    s = cv2.matchTemplate(gray(b, i, j, r + 1), gray(a, x, y, r), cv2.TM_CCOEFF_NORMED)

    def sub(v):
        l, c, h = v
        den = l + h - 2 * c
        return (l - h) / (2 * den) if den < 0 and c >= max(l, h) else 0.0

    return np.asarray(seed) + [i - x + sub(s[1]), j - y + sub(s[:, 1])], result["score"]


def sample(run, mode, session, seed, i, radius=3):
    name = mode if mode in ["front", "side", "orbbec"] else ("module2" if mode == "module" else "d405")
    d = run / session
    m = read(d / f"{name}{i}.json")
    X = read(run / ("module.json" if name == "module2" else "handeye.json")) if name in ["module2", "d405"] else None
    c = camera(d, name, i, X)
    a, b = [rgb(d / f"{name}{k}.png") for k in (0, i)]
    z = np.load(d / f"{name}{i}.npy") if name in ["orbbec", "d405"] else None
    start = time.perf_counter()
    uv, score = register(a, b, seed)
    o, v = ray(c, uv)
    xyz = frac = depth = None
    if z is not None:
        x, y = np.rint(uv).astype(int)
        win = np.rot90(z, -m["cw"] // 90)[y - radius : y + radius + 1, x - radius : x + radius + 1]
        good = win[vision.valid_depth(win)]
        frac = len(good) / win.size
        if len(good):
            depth = float(np.median(good)) * 1000
            xyz = o + v * (depth / (v @ c[0][:3, 2]))
    return dict(
        session=session,
        camera=name,
        uv=uv,
        ncc=score,
        stamp=m["stamp"],
        o=o,
        v=v,
        xyz=xyz,
        fraction=frac,
        depth_mm=depth,
        acquire=m["wait_s"],
        compute=time.perf_counter() - start,
    )


def reference(run, config):
    out = {}
    for k, t in config.items():
        tips = []
        for s, ij in t["touches"].items():
            c = read(run / s / "contacts.json")
            raw = np.array(c["tip"])
            if c["onset_s"] is None:
                # A separately reviewed light contact can precede a full stall.
                onset = t["reviewed_onset_s"][s]
                raw = np.array(min(c["trace"], key=lambda row: abs(row[0] - onset))[1:4])
            F = read(run / "handeye.json")
            offset = lattice([0, 0, F["L"][2], 0], np.array([ij]) * F["pitch"])[0]
            tips.append(raw + offset)
        out[k] = dict(mean=np.mean(tips, 0), individual=tips, ids=list(t["touches"]))
        print(k, np.round(out[k]["mean"], 2))
    return out


def refine(coarse, cam, fine):
    """Seed the search in the actual wrist frame and fully update u,v,axial depth.

    Association is reviewed over the full image. A coarse point outside the image
    cannot seed this method. A separate unrestricted reacquisition is method d.
    """
    seed = proj(cam, coarse)
    T, _, _, h, w = cam
    z0 = (coarse - T[:3, 3]) @ T[:3, 2]
    if z0 <= 0 or not (0 <= seed[0] < w and 0 <= seed[1] < h):
        return None, dict(predicted_uv=seed, reason="outside wrist image")
    duv = fine["uv"] - seed
    if fine["depth_mm"] is None:
        return None, dict(predicted_uv=seed, reason="no depth")
    dz = fine["depth_mm"] - z0
    o, v = ray(cam, seed + duv)
    return o + v * ((z0 + dz) / (v @ T[:3, 2])), dict(predicted_uv=seed, delta_uv=duv, delta_axial_mm=dz)


def evaluate(target, i, views, ref, far_cam):
    def rs(s):
        return [(views[k]["o"], views[k]["v"]) for k in s]

    rows = []
    for code, keys in zip(
        "abcdefgh", ["front side", "orbbec", "front", "far", "near", "module", "far other", "front side far"]
    ):
        modes = keys.split()
        sv = [views[k] for k in modes if k in views]
        p = gap = frac = shift = update = None
        start = time.perf_counter()
        if len(sv) == len(modes):
            if code in "ag":
                p, gap = tic.meet(rs(modes))
            elif code in "cf":
                p = plane(rs(modes)[0], ref[2])
            else:
                p = sv[-1]["xyz"]
                frac = sv[-1]["fraction"]
                if code == "h":
                    coarse, gap = tic.meet(rs(modes[:2]))
                    p, update = refine(coarse, far_cam, sv[-1])
                    if p is not None:
                        shift = p - coarse
                    elif update.get("reason") == "outside wrist image":
                        frac = None
        compute = time.perf_counter() - start + sum(x["compute"] for x in sv)
        cost = [x["acquire"] for x in sv]
        seconds = None
        if len(sv) == len(modes):
            seconds = compute + (max(cost[:2]) + sum(cost[2:]) if code in "ah" else sum(cost))
        e = p - ref if p is not None else None
        rows.append(
            dict(
                target=target,
                i=i,
                method=code,
                xyz=p,
                gap=gap,
                correction=shift,
                update=update,
                horizontal=None if e is None else np.linalg.norm(e[:2]),
                vertical=None if e is None else abs(e[2]),
                valid_fraction=frac,
                seconds=seconds,
            )
        )
    return rows


def measure(run, cfg, out):
    refs = reference(run, cfg)
    rows = []
    picks = {}
    for t, s in cfg.items():
        picks[t] = []
        for i in range(5):
            views = {mode: sample(run, mode, session, seed, i) for mode, (session, seed) in s["views"].items()}
            far = (
                camera(run / views["far"]["session"], "d405", i, read(run / "handeye.json")) if "far" in views else None
            )
            rows += evaluate(t, i, views, refs[t]["mean"], far)
            picks[t].append(views)
        for mode in s["views"]:
            assert len({v[mode]["stamp"] for v in picks[t]}) == 5
    dump(out / "measurements.json", dict(references=refs, views=picks, rows=rows))
    return rows


if __name__ == "__main__":
    run, out = map(Path, sys.argv[1:])
    measure(run, read(out / "selections.json"), out)
