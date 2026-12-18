"""Reconstruct reviewed upright pixels via tic.ray and tic.meet in the measured level frame, mm."""

from study import Path, Rotation, SimpleNamespace, cv2, dump, np, read, sys, tic, vision


def camera(d, c, i=0, X=None):
    m = read(d / f"{c}{i}.json")
    p = read(d / "pose.json")
    k = m["intr"]
    h, w = m["shape"][:2]
    if X is None:
        T = np.asarray(m["T"])
        T[:3, :] = np.array(p["B"]) @ T[:3, :]
        T[:3, 3] *= 1000
        T[2, 3] -= 1000 * p["table"]
    else:
        T = np.array(p["T"]) @ np.array(X["T"])
        k = X["intr"]
    return T, SimpleNamespace(**k), 0 if X and X.get("orientation") == "upright" else m["cw"], h, w


def ray(cam, uv):
    T, f, cw, h, w = cam
    u, v = uv
    if cw == 90:
        u, v = v, h - 1 - u
    if cw == 270:
        u, v = w - 1 - v, u
    return tic.ray(T, f, [u, v])


def plane(r, z):
    o, v = r
    return o + v * (z - o[2]) / v[2]


def proj(cam, pt):
    T, f, cw, h, w = cam
    u, v = tic.project(T, f, pt)
    return np.array([h - 1 - v, u] if cw == 90 else [u, v])


if __name__ == "__main__" and sys.argv[1] not in (
    "planes",
    "solve",
    "anchor",
    "audit",
    "locate",
    "module",
    "show",
    "under",
):
    d = Path(sys.argv[1])
    cams = [camera(d, c) for c in ("front", "side", "orbbec")]
    print("tip projection", *[proj(c, read(d / "pose.json")["tip"]) for c in cams])
    for k, uvs in read(sys.argv[2]).items():
        rs = [ray(c, uv) for c, uv in zip(cams, uvs) if uv]
        print("plane", *[plane(r, 30).round(1) for r in rs])
        x, g = tic.meet(rs)
        print(k, x.round(2), round(g, 2), "reprojected", *[proj(c, x).round(1) for c in cams])


def cloud(d, cam="d405", index=0):
    k = read(d / f"{cam}{index}.json")["intr"]
    z = np.load(d / f"{cam}{index}.npy")
    v, u = np.indices(z.shape)
    return np.dstack(((u - k["cx"]) / k["fx"] * z, (v - k["cy"]) / k["fy"] * z, z))


def fit(d):
    P = cloud(d).reshape(-1, 3)[::23]
    return vision._fit_planes(P[vision.valid_depth(P[:, 2])], 3, 160, 0.002, np.random.default_rng(1))


def planes(dirs):
    for d in dirs:
        print(d, "tip", np.round(read(d / "pose.json")["tip"], 1))
        for p in fit(d):
            print(p["normal"].round(3), *[round(p[k], 4) for k in ("offset_m", "share", "rms_mm")])


if __name__ == "__main__" and sys.argv[1] == "planes":
    planes(map(Path, sys.argv[2:]))


def holes(im):
    """Dark ellipses surrounded by green. Retain edge geometry and fit centre."""
    g = im[:, :, 1]
    mask = cv2.inRange(cv2.cvtColor(im, cv2.COLOR_BGR2HSV), np.array([30, 40, 32]), np.array([95, 255, 255]))
    c = max(cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0], key=cv2.contourArea)
    m = cv2.drawContours(np.zeros_like(g), [c], -1, 255, -1)
    bg = cv2.dilate(g, np.ones((25, 25), np.uint8))
    a = ((g < bg * 0.62) & (m > 0)).astype("uint8")
    ans = []
    for c in cv2.findContours(a, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)[0]:
        if len(c) < 10 or cv2.contourArea(c) < 25:
            continue
        (u, v), (b, l), angle = cv2.fitEllipse(c)
        if b > 4 and b / l > 0.23 and 0.69 < cv2.contourArea(c) / (b * l * np.pi / 4) < 1.25:
            ans.append([u, v])
    return np.array(ans)


def grids(run, corners, step):
    from scipy.spatial import cKDTree

    ids = np.float32([[i, j] for i in range(16) for j in range(5)])
    out = {}
    for name, marks in corners.items():
        d = run / name
        im = cv2.imread(str(d / "d4050.png"))
        pts = holes(im)
        H = cv2.getPerspectiveTransform(ids[[0, 75, 79, 4]], np.float32(marks))
        for it in range(3):
            pred = cv2.perspectiveTransform(ids[None], H)[0]
            dist, idx = cKDTree(pts).query(pred)
            ok = dist < 6
            H = cv2.findHomography(ids[ok], pts[idx[ok]], cv2.RANSAC, 2)[0]
        for i, (u, v) in enumerate(pred):
            cv2.circle(im, (round(u), round(v)), 3, (0, 0, 255) if ok[i] else (0, 200, 255), 1)
        cv2.imwrite(str(d / "grid.jpg"), im)
        print(name, len(pts), sum(ok), np.round(np.median(dist[ok]), 2))
        out[name] = [ids[ok] * step, pts[idx[ok]], np.array(read(d / "pose.json")["T"]), H]
    return out


def rot(r):
    return Rotation.from_rotvec(r).as_matrix()


def rigid(R, t):
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = t
    return T


def matrix(k):
    return np.array([[k["fx"], 0, k["cx"]], [0, k["fy"], k["cy"]], [0, 0, 1.0]])


def lattice(x, ids):
    a = x[2]
    c, s = np.cos(a), np.sin(a)
    return np.c_[ids @ np.array([[c, s], [s, -c]]) + x[:2], np.full(len(ids), x[3])]


def pixels(P, T, K):
    q = (P - T[:3, 3]) @ T[:3, :3] @ K.T
    return q[:, :2] / q[:, 2, None]


def solve(run, step, seed):
    from scipy.optimize import least_squares

    data = grids(run, read(run / "corners.json"), step)
    d = run / next(iter(data))
    k = read(d / "d4050.json")["intr"]
    K = matrix(k)
    ids, uv, T, H = next(iter(data.values()))
    P = lattice(seed, ids)
    _, r, t = cv2.solvePnP(P, uv, K, None)
    X = np.linalg.inv(T) @ np.linalg.inv(rigid(rot(r.ravel()), t.ravel()))

    def unpack(p):
        return rigid(rot(p[:3]), p[3:6]), p[6:]

    def score(p):
        X, L = unpack(p)
        return [pixels(lattice(L, i), T @ X, K) - u for i, u, T, H in data.values()]

    p0 = np.r_[Rotation.from_matrix(X[:3, :3]).as_rotvec(), X[:3, 3], seed]
    sol = least_squares(lambda p: np.vstack(score(p)).ravel(), p0, loss="soft_l1", f_scale=2, x_scale="jac")
    X, L = unpack(sol.x)
    errs = score(sol.x)
    print("X", X.round(4), "rack", L, "rms", np.mean(np.sum(np.vstack(errs) ** 2, axis=1)) ** 0.5)
    report = {}
    for (name, (i, u, T, H)), e in zip(data.items(), errs):
        r = np.sqrt(np.mean(np.sum(e**2, axis=1)))
        p = fit(run / name)
        print(
            name,
            round(r, 2),
            "camera height",
            round((T @ X)[2, 3], 2),
            "planes",
            [(round(z["offset_m"] * 1000, 1), round(z["share"], 2)) for z in p],
        )
        report[name] = dict(n=len(i), rms_px=r, planes=p, indices=i / step, uv=u, T=T, H=H)
    dump(run / "fit.json", dict(T=X, intr=k, L=L, pitch=step, views=report))


if __name__ == "__main__" and sys.argv[1] == "solve":
    solve(Path(sys.argv[2]), float(sys.argv[3]), list(map(float, sys.argv[4:])))


def anchor(run):
    """Combine the table observations with the optical grid fit, and leave out each pose in turn."""
    from scipy.optimize import least_squares

    F = read(run / "fit.json")
    K = matrix(F["intr"])
    A = np.array(F["T"])
    s = F["pitch"]
    seed = np.r_[Rotation.from_matrix(A[:3, :3]).as_rotvec(), A[:3, 3], F["L"]]

    def err(p, n):
        X = rigid(rot(p[:3]), p[3:6])
        v = F["views"][n]
        T = np.array(v["T"]) @ X
        q = lattice(p[6:], np.array(v["indices"]) * s)
        uv = pixels(q, T, K)
        return uv - v["uv"], T[2, 3] - 1000 * v["planes"][0]["offset_m"]

    def opt(names):
        return least_squares(
            lambda p: np.hstack([np.r_[e.ravel(), z * 3] for e, z in [err(p, n) for n in names]]),
            seed,
            loss="soft_l1",
            x_scale="jac",
        ).x

    p = opt(F["views"])
    F["T"] = rigid(rot(p[:3]), p[3:6])
    F["L"] = p[6:]
    allerr = []
    held = []
    table = []
    for n, v in F["views"].items():
        e, z = err(p, n)
        h, _ = err(opt([a for a in F["views"] if a != n]), n)
        allerr.extend(e)
        held.extend(h)
        table.append(z)
        v.update(plane_error_mm=z, fit_rms_px=np.mean((e**2).sum(1)) ** 0.5, held_rms_px=np.mean((h**2).sum(1)) ** 0.5)
    F["summary"] = {
        k: np.sqrt(np.mean(np.sum(np.array(e) ** 2, axis=1)))
        for k, e in [("in_sample_px", allerr), ("leave_pose_out_px", held)]
    }
    F["summary"].update(table_rms_mm=np.mean(np.square(table)) ** 0.5, holes=len(allerr))
    print(F["T"], F["L"], F["summary"])
    dump(run / "handeye.json", F)
    if (run / "fixed").is_dir():
        audit(run, [])


def audit(run, names):
    F = read(run / "handeye.json")
    fixed = run / "fixed"
    streams = [c for c in ("front", "side", "orbbec") if (fixed / f"{c}0.json").exists()]
    cams = [camera(fixed, c) for c in streams]
    for n in names:
        d = run / n
        p = read(d / "pose.json")
        T = np.array(p["T"]) @ F["T"]
        print(
            n,
            "tip",
            np.round(p["tip"], 1),
            "cam",
            T[:3, 3].round(1),
            "tip uv",
            *[proj(c, p["tip"]).round() for c in cams],
        )
        for c in ["d405", "module2"]:
            if c == "module2" and not (run / "module.json").exists():
                continue
            M = F if c == "d405" else read(run / "module.json")
            W = np.array(p["T"]) @ M["T"]
            print(
                c,
                pixels(lattice(F["L"], np.array([[0, 0], [15, 0], [15, 4], [0, 4]]) * F["pitch"]), W, matrix(M["intr"]))
                .round()
                .tolist(),
            )
    corners = lattice(F["L"], np.array([[0, 0], [15, 0], [15, 4], [0, 4]]) * F["pitch"])
    for name, cam in zip(streams, cams):
        uv = np.rint([proj(cam, pt) for pt in corners]).astype(np.int32)
        print(name, "predicted rack corners", uv.tolist())
        image = cv2.imread(str(fixed / f"{name}0.png"))
        if image is not None:
            cv2.polylines(image, [uv], True, (0, 0, 255), 2)
            cv2.imwrite(str(fixed / f"{name}_grid.jpg"), image)


if __name__ == "__main__" and sys.argv[1] == "anchor":
    anchor(Path(sys.argv[2]))


if __name__ == "__main__" and sys.argv[1] == "audit":
    audit(Path(sys.argv[2]), sys.argv[3:])


def locate(run, selections):
    F = read(run / "handeye.json")
    for name, views in read(selections).items():
        rays = []
        for frame, uv in views.items():
            if frame in ["front", "side", "orbbec"]:
                cam = camera(run / "fixed", frame)
            else:
                cam = camera(run / frame, "d405", X=F)
            r = ray(cam, uv)
            rays.append(r)
            print(name, frame, uv, end=" ")
            if frame not in ["front", "side"]:
                DD = cloud(run / ("fixed" if frame == "orbbec" else frame), "orbbec" if frame == "orbbec" else "d405")
                u, v = uv
                q = DD[v - 3 : v + 4, u - 3 : u + 4]
                z = q[:, :, 2]
                z = z[vision.valid_depth(z)]
                if len(z):
                    xyz = r[0] + r[1] * (np.median(z) * 1000 / (r[1] @ cam[0][:3, 2]))
                    print("depth", xyz.round(1), len(z), end=" ")
            print()
        if len(rays) > 1:
            x, g = tic.meet(rays)
            print("meet", x.round(1), "gap", round(g, 1))


if __name__ == "__main__" and sys.argv[1] == "locate":
    locate(Path(sys.argv[2]), sys.argv[3])


def module_fit(run):
    """Calibrate module2 in upright pixels on the independently reviewed rack indices."""
    from scipy.optimize import least_squares

    F = read(run / "handeye.json")
    data = {}
    for name, marks in read(run / "mcorners.json").items():
        ij = [[15, i] for i in range(4)] + [[14 - i, 0] for i in range(len(marks) - 4)]
        ij, uv = zip(*[(a, b) for a, b in zip(ij, marks) if b])
        pts = lattice(F["L"], np.array(ij) * F["pitch"])
        T = np.array(read(run / name / "end.json")["T"])
        data[name] = ((pts - T[:3, 3]) @ T[:3, :3], np.array(uv) * 2)

    def dec(p):
        X = rigid(rot(p[:3]), p[3:6])
        K = dict(fx=p[6], fy=p[6], cx=p[7], cy=p[8])
        return X, K

    def err(p, n):
        X, k = dec(p)
        pts, uv = data[n]
        return pixels(pts, X, matrix(k)) - uv

    w, h = read(run / next(iter(data)) / "module20.json")["shape"][:2]
    P, U = map(np.vstack, zip(*data.values()))
    k = matrix(dict(fx=1450.0, fy=1450.0, cx=w / 2, cy=h / 2))
    _, r, t = cv2.solvePnP(P, U.astype(float), k, None)
    X = np.linalg.inv(rigid(rot(r.ravel()), t.ravel()))
    p0 = np.r_[Rotation.from_matrix(X[:3, :3]).as_rotvec(), X[:3, 3], k[0, 0], w / 2, h / 2]
    p = least_squares(
        lambda p: np.r_[np.vstack([err(p, n) for n in data]).ravel(), (p[7:] - p0[7:]) / 8],
        p0,
        loss="soft_l1",
        f_scale=6,
        x_scale="jac",
    ).x
    X, k = dec(p)
    print(X, k)
    for n in data:
        print(n, np.round(np.linalg.norm(err(p, n), axis=1), 1))
    rms = np.sqrt(np.mean(np.sum(np.vstack([err(p, n) for n in data]) ** 2, axis=1)))
    print(rms)
    dump(run / "module.json", dict(T=X, intr=k, rms_px=rms, orientation="upright"))


if __name__ == "__main__" and sys.argv[1] == "module":
    module_fit(Path(sys.argv[2]))


def show_predictions(run, src, names):
    F = read(run / "handeye.json")
    for name in names:
        d = run / name
        for c in ["front", "side", "orbbec"] if name == "fixed" else ["d405", "module2"]:
            M = F if c == "d405" else read(run / "module.json")
            if not (d / (c + "0.json")).exists() and c != "module2":
                continue
            T = np.array(read(d / "pose.json")["T"]) @ M["T"]
            pts = read(src)
            print(
                name,
                c,
                [
                    (
                        n,
                        proj(camera(d, c), x).round(1).tolist()
                        if name == "fixed"
                        else pixels(np.array([x]), T, matrix(M["intr"]))[0].round(1).tolist(),
                    )
                    for n, x in pts.items()
                ],
            )


if __name__ == "__main__" and sys.argv[1] == "show":
    show_predictions(Path(sys.argv[2]), sys.argv[3], sys.argv[4:])


def check_under(run, name, z, point=None):
    """Extend tip-in-cameras to project the vertical onto a D405 image using this run's hand-eye.

    Reviewed-vertical-move and inspect-grasp-alignment assume a known camera or an image axis.
    Here tic.project operates on a moving camera and a saved tip measurement.
    """
    d = run / name
    F = read(run / "handeye.json")
    cam = camera(d, "d405", X=F)
    tip = read(d / "pose.json")["tip"]
    uv = proj(cam, tip[:2] + [z])
    im = cv2.imread(str(d / "d4050.png"))
    cv2.drawMarker(im, tuple(np.rint(uv).astype(int)), (0, 0, 255), cv2.MARKER_CROSS, 18, 2)
    print(name, "tip", np.round(tip, 1), "at z", z, uv.round(1), "camera", cam[0][:3, 3].round(1))
    if point is not None:
        print("selected", plane(ray(cam, point), z).round(1))
        cv2.circle(im, tuple(point), 7, (255, 0, 0), 1)
    cv2.imwrite(str(d / "below.png"), im)


if __name__ == "__main__" and sys.argv[1] == "under":
    check_under(Path(sys.argv[2]), sys.argv[3], float(sys.argv[4]), list(map(int, sys.argv[5:])) or None)
