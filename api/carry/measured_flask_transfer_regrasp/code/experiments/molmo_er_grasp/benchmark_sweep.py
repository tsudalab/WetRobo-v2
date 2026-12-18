"""Offline exact-distance sweep benchmark, created 2026-10-11.

Reads archived NPZ only; never creates an Arm or camera client, never moves
hardware, and does not modify the runtime validator. Samples evenly spaced
archived poses, compares scalar KD queries with one flattened batch (workers 1
and a bounded 4), and measures FK in a standalone IK model if --checkout is
provided. Extrapolation is labelled; archived processing includes segmentation
and cannot be attributed to KD/FK without live profiling (not performed here).
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np
from scipy.spatial import cKDTree


def elapsed(call):
    begin = time.perf_counter()
    result = call()
    return result, time.perf_counter()-begin


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('--samples', type=int, default=64)
    parser.add_argument('--checkout', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--verify-optimized', action='store_true', help='Compare every saved pose with optimized runtime helper')
    args = parser.parse_args()
    saved, load_seconds = elapsed(lambda: dict(np.load(args.archive)))
    if args.verify_optimized:
        from validate_pose import sweep_distances
        measured, seconds = elapsed(lambda: sweep_distances(saved['tool_local'], saved['origins'], saved['rotations'], saved['cloud']))
        comparisons = {}
        for label, actual, expected in zip(('distance', 'nearest_tool', 'nearest_obstacle'), measured,
                                          (saved['distances'], saved['closest_tool'], saved['closest_obstacles'])):
            comparisons[label] = {'exactly_equal': bool(np.array_equal(actual, expected)),
                                  'max_absolute_difference_m': float(np.max(np.abs(actual-expected)))}
        report = {'archive': str(args.archive.resolve()), 'offline_only': True,
                  'full_pose_count': len(saved['q']), 'query_seconds': seconds,
                  'chunk_size': 64, 'workers': 4, 'comparisons': comparisons,
                  'all_exactly_equal': all(item['exactly_equal'] for item in comparisons.values())}
        args.output.write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report, indent=2))
        if not report['all_exactly_equal']:
            raise SystemExit(1)
        return
    indices = np.unique(np.linspace(0, len(saved['q'])-1, min(args.samples, len(saved['q']))).astype(int))
    origins, rotations, local = saved['origins'][indices], saved['rotations'][indices], saved['tool_local']
    tree, build_seconds = elapsed(lambda: cKDTree(saved['cloud']))
    vertices, transform_seconds = elapsed(lambda: np.einsum('pj,nkj->npk', local, rotations)+origins[:, None, :])

    def scalar():
        dist, nearest = [], []
        for row in vertices:
            d, n = tree.query(row)
            dist.append(d)
            nearest.append(n)
        return np.asarray(dist), np.asarray(nearest)

    reference, scalar_seconds = elapsed(scalar)
    results = []
    for workers in (1, 4):
        batch, seconds = elapsed(lambda: tree.query(vertices.reshape(-1, 3), workers=workers))
        d = batch[0].reshape(reference[0].shape)
        n = batch[1].reshape(reference[1].shape)
        results.append({'workers': workers, 'seconds': seconds,
                        'max_distance_difference_m': float(np.max(np.abs(d-reference[0]))),
                        'identical_nearest_indices': bool(np.array_equal(n, reference[1])),
                        'speedup_vs_scalar': scalar_seconds/seconds})
    archive_dist = reference[0].min(axis=1)
    report = {'archive': str(args.archive.resolve()), 'offline_only': True,
              'full_pose_count': len(saved['q']), 'sampled_pose_count': len(indices),
              'tool_vertex_count': len(local), 'cloud_point_count': len(saved['cloud']),
              'sampled_transformed_vertices_bytes': vertices.nbytes,
              'load_seconds': load_seconds, 'tree_build_seconds': build_seconds,
              'sampled_transform_seconds': transform_seconds, 'sampled_scalar_query_seconds': scalar_seconds,
              'scalar_full_query_extrapolated_seconds': scalar_seconds*len(saved['q'])/len(indices),
              'max_replay_min_distance_difference_m': float(np.max(np.abs(archive_dist-saved['distances'][indices]))),
              'batch_queries': results}
    if args.checkout:
        sys.path.insert(0, str(args.checkout))
        from robot.arm.ik_solver import SingleArmIK
        model = SingleArmIK(str(args.checkout/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),
                            joint_names=[f'left_arm_joint{i}' for i in range(1, 7)], ee_frame='left_arm_ee')
        model.init(saved['q'][0])
        def all_fk():
            output = []
            for q in saved['q']:
                model.update_configuration(q)
                pose = model.forward_kinematics()
                output.append((np.asarray(pose.translation()).copy(), np.asarray(pose.rotation().as_matrix()).copy()))
            return output
        poses, seconds = elapsed(all_fk)
        report['full_fk_seconds'] = seconds
        report['max_fk_origin_difference_m'] = float(np.max(np.abs(np.asarray([pose[0] for pose in poses])-saved['origins'])))
    metadata = args.archive.with_suffix('.json')
    if metadata.exists():
        original = json.loads(metadata.read_text())
        report['archived_processing_seconds'] = original['result'].get('cloud_and_sweep_processing_s')
        report['archived_capture_age_s'] = original['result'].get('capture_age_s')
    report['limits'] = ['sample extrapolation does not profile live target segmentation or point-cloud construction',
                        'batching uses identical KD-tree and exact eps=0 queries; workers=4 bounded to local CPU',
                        'no runtime optimization applied']
    args.output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
