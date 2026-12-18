"""Review native calibration patch correspondence on saved images, 2026-10-24.

find_api located hub.calibrate.refine_marks/fit_marked. This adapter only calls
refine_marks, saves proposed marks and annotates the original images for review;
it neither fits nor installs a transform and never commands hardware.
The depth audit extends this existing adapter and imports the existing
rgbd_correspondence.audit.panel overlay. Unlike hub.calibrate, it only compares
archived measurements and publishes diagnostics; calibration remains native.
Optional --find-api-query composes this review with hub.apis.search in one
report, as requested by directive 133; it never executes a returned suggestion.
"""
import argparse
import json
from pathlib import Path
import sys
from PIL import Image, ImageDraw
import numpy as np


def depth_summary(depth):
    """Summarize saved sensor values without estimating any calibration."""
    valid = depth[np.isfinite(depth) & (depth > 0)]
    return dict(shape=list(depth.shape), dtype=str(depth.dtype),
                positive_fraction=float(valid.size / depth.size),
                quantiles_m=np.quantile(valid, [0, .1, .5, .9, 1]).tolist()
                if valid.size else [])


def audit_depth(record, output, observation_directory=None):
    """Compare archived marked-depth motion to flange motion without fitting.

    Reuse audit2026-10-28: hub.calibrate owns calibration; rgbd_correspondence
    provides native depth overlays. Import its panel instead of copying it.
    Tool rotation can contribute to distance mismatch; this is diagnostic only.
    """
    source = json.loads(Path(record).read_text())
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'see/rgbd_correspondence'))
    from audit import panel
    samples = sorted(source['samples'], key=lambda row: row['pose'])
    first = samples[0]
    rows = []
    for row in samples:
        stem = Path(source['run_dir'])/f"{source['camera']}_{row['pose']:02d}"
        with np.load(stem.with_suffix('.npz')) as data:
            summary = depth_summary(data['depth'])
        robot_delta = np.asarray(row['robot']) - first['robot']
        depth_delta = np.asarray(row['point']) - first['point']
        rows.append(dict(pose=row['pose'], marked_px=row['marked_px'], depth_summary=summary,
            marked_camera_depth_m=row['point'][2],
            robot_distance_m=float(np.linalg.norm(robot_delta)),
            marked_depth_distance_m=float(np.linalg.norm(depth_delta)),
            image_delta_px=(np.asarray(row['marked_px'])-first['marked_px']).tolist()))
    for row in samples[:2]:
        stem = Path(source['run_dir'])/f"{source['camera']}_{row['pose']:02d}"
        rgb = np.asarray(Image.open(stem.with_suffix('.jpg')).convert('RGB'))
        with np.load(stem.with_suffix('.npz')) as data:
            depth = data['depth']
        canvas = Image.new('RGB', (1440, 670), 'white')
        for index, (pic, title) in enumerate(zip(panel(rgb, depth), ['RGB','Native depth overlay','Depth edges'])):
            tile = Image.fromarray(pic)
            draw = ImageDraw.Draw(tile)
            u, v = row['marked_px']
            draw.ellipse((u-6,v-6,u+6,v+6), outline='magenta', width=3)
            tile.thumbnail((480,640))
            canvas.paste(tile, (480*index, 25))
            ImageDraw.Draw(canvas).text((480*index+5,5), title, fill='black')
        canvas.save(output/f"pose{row['pose']}_depth.png")
    result = dict(source=str(record), run_dir=source['run_dir'], camera=source['camera'],
        samples=rows, hardware_actions=False, calibration_changed=False,
        limitation='Marked RGB/depth correspondence versus flange travel; tool rotation and sensor depth may contribute. No transform is fitted.')
    if observation_directory is not None:
        observation_directory = Path(observation_directory)
        with np.load(observation_directory/'frame.npz') as data:
            rgb, depth = data['rgb'], data['depth']
        result['comparison_observation'] = dict(
            directory=str(observation_directory), depth_summary=depth_summary(depth),
            report=json.loads((observation_directory/'report.json').read_text()))
        tiles = panel(rgb, depth)
        Image.fromarray(np.concatenate(tiles, axis=1)).save(output/'comparison_depth.png')
    (output/'audit.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def review_marks(*, hub_root, record, first_point, output):
    sys.path.insert(0, str(hub_root))
    from hub.calibrate import refine_marks
    source = json.loads(Path(record).read_text())
    camera, run_dir = source["camera"], Path(source["run_dir"])
    samples = sorted(source["samples"], key=lambda row: row["pose"])
    delta = [first_point[i] - samples[0]["marked_px"][i] for i in range(2)]
    rough = {str(s["pose"]): [s["marked_px"][i] + delta[i] for i in range(2)]
             for s in samples}
    refined = refine_marks(run_dir, camera, rough)
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    spec = {"run_dir": str(run_dir), "marks": {camera: refined}}
    (output / "marks.json").write_text(json.dumps(spec, indent=2) + "\n")
    sheet = Image.new("RGB", (4 * 240, ((len(refined) + 3) // 4) * 250), "white")
    for index, (pose, point) in enumerate(sorted(refined.items(), key=lambda x: int(x[0]))):
        frame = Image.open(run_dir / f"{camera}_{int(pose):02d}.jpg").convert("RGB")
        draw = ImageDraw.Draw(frame)
        u, v = point
        draw.ellipse((u-4, v-4, u+4, v+4), outline="red", width=2)
        tile = frame.crop((int(u)-120, int(v)-120, int(u)+120, int(v)+120))
        x, y = index % 4 * 240, index // 4 * 250
        sheet.paste(tile, (x, y + 10))
        ImageDraw.Draw(sheet).text((x, y), f"{camera} pose {pose}: {u:.1f}, {v:.1f}", fill="black")
    sheet.save(output / "review.png")
    return {"spec": str(output / "marks.json"), "review": str(output / "review.png"),
            "motion_commanded": False, "calibration_changed": False}


def review_and_find_api(*, hub_root, record, output, audit_depth_only=False,
                       first_point=None, observation_directory=None,
                       find_api_query=None):
    """Run the existing review and optional native API search; retain both receipts."""
    if audit_depth_only:
        result = audit_depth(record, output, observation_directory)
    else:
        result = review_marks(hub_root=hub_root, record=record,
                              first_point=first_point, output=output)
    if find_api_query:
        sys.path.insert(0, str(hub_root))
        from hub.apis import search
        result = dict(review=result, available_apis=search(find_api_query, limit=5),
                      suggested_apis_executed=False)
        (Path(output)/'combined_report.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub-root", type=Path, required=True)
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--first-point", type=float, nargs=2)
    parser.add_argument("--audit-depth", dest="audit_depth_only", action="store_true")
    parser.add_argument("--observation-directory", type=Path)
    parser.add_argument("--find-api-query")
    parser.add_argument("--output", type=Path, required=True)
    args = vars(parser.parse_args())
    if not args['audit_depth_only'] and args['first_point'] is None:
        parser.error('--first-point is required for mark review')
    result = review_and_find_api(**args)
    print(json.dumps(result, indent=2))
