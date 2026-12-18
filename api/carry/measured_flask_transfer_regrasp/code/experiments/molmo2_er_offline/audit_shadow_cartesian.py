#!/usr/bin/env python3
"""Audit recorded Piper input and hypothetical MolmoAct2 Cartesian shadow output.

Last checked 2026-10-10 against the pinned base checkpoint normalization code.
Read-only local files: no camera, GPU, robot or model calls. Reconstructs the
declared gravity-levelled xyz-Euler hypothesis independently; numerical range
checks do not validate its physical semantics. Missing outputs remain pending.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import uuid

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import render_routes as common


HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit_input(observation, stats_path):
    obs = json.loads(observation.read_text())
    stats_payload = json.loads(stats_path.read_text())
    stats = stats_payload['metadata_by_tag']['franka_molmoact']['state_stats']
    raw = obs['before']
    vertical = np.asarray(obs['profile']['frame']['vertical_m'], float)
    up = vertical / np.linalg.norm(vertical)
    forward = np.array([1., 0., 0.])
    forward -= np.dot(forward, up) * up
    forward /= np.linalg.norm(forward)
    basis = np.column_stack((forward, np.cross(up, forward), up))
    orientation = basis.T @ np.asarray(raw['ee_rotation_matrix_robot_from_api_site'])
    # Independent closed form for extrinsic xyz Euler, non-gimbal-lock branch.
    ry = math.asin(float(np.clip(-orientation[2, 0], -1, 1)))
    if abs(math.cos(ry)) < 1e-6:
        raise ValueError('Independent Euler extraction does not support gimbal lock')
    angles = [math.atan2(orientation[2, 1], orientation[2, 2]), ry,
              math.atan2(orientation[1, 0], orientation[0, 0])]
    state = np.r_[basis.T @ raw['ee_translation_robot_m'], angles, raw['gripper_ratio']].astype(np.float32)
    entries = []
    for i, name in enumerate(stats['names']):
        value = float(state[i])
        low, high = stats['q01'][i], stats['q99'][i]
        unbounded = 2 * (value - low) / max(high - low, 1e-6) - 1
        masked = stats.get('mask', [True] * 7)[i]
        entries.append({'name': name, 'value': value, 'q01': low, 'q99': high,
            'min': stats['min'][i], 'max': stats['max'][i],
            'outside_q01_q99': value < low or value > high,
            'outside_observed_min_max': value < stats['min'][i] or value > stats['max'][i],
            'excess_fraction_of_quantile_span': max(low-value, value-high, 0) / (high-low),
            'normalization_enabled': masked, 'normalized_before_clipping': unbounded if masked else value,
            'normalized_after_clipping': float(np.clip(unbounded, -1, 1)) if masked else value,
            'normalizer_saturates': bool(masked and (value < low or value > high))})
    return {'observation_sha256': digest(observation), 'norm_stats_sha256': digest(stats_path),
        'normalization_mode': stats_payload['norm_mode'], 'state': state.tolist(), 'dimensions': entries,
        'robot_from_policy_rotation': basis.tolist(),
        'rotation_determinant': float(np.linalg.det(basis)),
        'rotation_orthogonality_max_error': float(np.max(abs(basis.T @ basis - np.eye(3)))),
        'same_recorded_joints_before_after': obs['max_joint_difference_rad'] == 0,
        'frame_and_scale_findings': [
            'Gravity determines two tilt angles, not source yaw, origin, TCP or metric scale.',
            'The hypothesis retains the Piper API-site origin and sets policy +x from robot +x.',
            'Extrinsic xyz Euler is a declared hypothesis; source rx/ry/rz convention remains unverified.',
            'Piper opening ratio is used directly; source polarity and width calibration remain unverified.',
            'Range membership is a marginal numerical check, not a likelihood or transfer-validity test.',
            'Clipping can erase how far the measured input exceeds source quantiles.',
            'Image ordering and side rotation do not establish source camera extrinsics.',
            'This trial cannot separate domain/state-mapping mismatch from model capability.'
        ]}


def audit_results(path, input_audit):
    if not path.is_file():
        return {'status': 'not_received', 'results': []}
    data = json.loads(path.read_text())
    if data.get('dispatch_eligible') is not False or data.get('hardware_actions') is not False:
        raise ValueError('Shadow results must explicitly remain ineligible for dispatch')
    if data['source_observation_sha256'] != input_audit['observation_sha256']:
        raise ValueError('Observation provenance mismatch')
    if not np.allclose(data['hypothetical_policy_state'], input_audit['state'], atol=1e-6, rtol=0):
        raise ValueError('Independent input reconstruction disagrees')
    rows = []
    seen = set()
    for record in data.get('results', []):
        key = record['task_id'], record['seed']
        if key in seen or key[0] not in ('up', 'down', 'hold') or key[1] not in (9120, 9121):
            raise ValueError('Duplicate or unexpected instruction/seed')
        seen.add(key)
        actions = np.asarray(record['actions'], float)
        if actions.shape != (10, 7) or not np.isfinite(actions).all():
            raise ValueError('Invalid recorded action array')
        prefixes = np.cumsum(actions[:, :3], axis=0)
        total = prefixes[-1]
        rows.append({'task_id': key[0], 'seed': key[1], 'task': record['task'],
            'seconds': record['seconds'], 'shape': list(actions.shape), 'all_finite': True,
            'first_translation_if_global_metric_delta_m': actions[0, :3].tolist(),
            'sum_translation_if_global_metric_delta_m': total.tolist(),
            'sum_translation_norm_if_global_metric_delta_m': float(np.linalg.norm(total)),
            'max_prefix_norm_if_global_metric_delta_m': float(np.max(np.linalg.norm(prefixes, axis=1))),
            'sum_rotation_components_raw': np.sum(actions[:, 3:6], axis=0).tolist(),
            'gripper_raw_min_max': [float(actions[:, 6].min()), float(actions[:, 6].max())],
            'vertical_sign_under_hypothesis': 'up' if total[2] > 0 else 'down' if total[2] < 0 else 'zero',
            'source_recorded_vertical_sum_matches': abs(float(total[2])-record['conditional_vertical_sum_m']) < 1e-9})
    if data['status'] == 'completed' and len(seen) != 6:
        raise ValueError('Completed report requires all three tasks at both seeds')
    return {'status': data['status'], 'source_result_sha256': digest(path), 'revision': data['revision'],
        'load_seconds': data.get('load_seconds'), 'peak_allocated_gib': data.get('peak_allocated_gib'),
        'gpu': data.get('gpu'), 'results': rows,
        'interpretation': 'Only conditional algebraic sums under a fixed global metric delta hypothesis; not verified physical displacement, rollout or task success. Rotation component sums are not composed 3D rotations.'}


def render(summary, output):
    canvas = Image.new('RGB', (1100, 1420), '#f5f5f2')
    draw = ImageDraw.Draw(canvas)
    def line(text, y, size=23, color='#192937'):
        face = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', size)
        draw.text((28, y), text, font=face, fill=color)
    line('MolmoAct2 / Piper 保存観測の shadow test', 20, 33)
    line('実機未実行・座標/回転/開閉の対応は未検証', 72, 27, '#9c2733')
    line('dispatch_eligible = false | 数値を実機へ送る許可ではありません', 115)
    dims = summary['input']['dimensions']
    line('入力7次元：元モデルの周辺分布と比較', 170, 29)
    line('次元       入力値       q01 ～ q99              正規化後     範囲外', 218, 22)
    for i, row in enumerate(dims):
        line(f"{row['name']:<9} {row['value']:>8.4f}     {row['q01']:>7.3f} ～ {row['q99']:>7.3f}        {row['normalized_after_clipping']:>6.3f}       {'q外' if row['outside_q01_q99'] else '内'}", 258+i*39, 22,
             '#a12d31' if row['normalizer_saturates'] else '#192937')
    line(f"q01–q99外: {sum(d['outside_q01_q99'] for d in dims)}/7、min–max外: {sum(d['outside_observed_min_max'] for d in dims)}/7", 550)
    line('範囲内でも意味が一致する保証はありません。開閉は正規化対象外。', 588, 22)
    line('上・下・静止 × 2 seed：保存結果', 651, 29)
    results = summary['output']['results']
    if not results:
        line('未取得：モデル出力・推論時間を生成していません', 705, 26, '#9c2733')
    else:
        line('条件 / seed      仮定下の合計 XYZ [mm]             合計長さ     推論秒', 702, 21)
        for i, row in enumerate(sorted(results, key=lambda r: (r['seed'], ('up','down','hold').index(r['task_id'])))):
            xyz = np.asarray(row['sum_translation_if_global_metric_delta_m'])*1000
            norm = row['sum_translation_norm_if_global_metric_delta_m']*1000
            line(f"{row['task_id']:<5} {row['seed']}     {xyz[0]:>7.1f} {xyz[1]:>7.1f} {xyz[2]:>7.1f}             {norm:>7.1f}       {row['seconds']:.3f}", 743+i*42, 23)
    line('XYZの単純加算は「同一座標系・m単位の増分」という仮説です。', 1040, 23, '#9c2733')
    line('物理的な移動距離・安全な経路・指示達成は示していません。', 1080, 23)
    line('gravityで傾きを補正しても、元Frankaの原点・TCP・yawは未同定。', 1120, 22)
    line('xyz Eulerと開閉比率は仮置き。元データとの対応検証が必要です。', 1160, 22)
    out = summary['output']
    if out.get('load_seconds') is not None:
        line(f"モデル読込 {out['load_seconds']:.1f}s は表の推論時間に含めません。", 1220, 22)
    if out.get('peak_allocated_gib') is not None:
        line(f"VRAM peak allocated {out['peak_allocated_gib']:.2f} GiB | {out['gpu']}", 1260, 22)
    if results:
        line('初回呼出しも表示。定常速度・カメラ更新周波数の評価ではありません。', 1300, 21)
    line('この試験だけでは、入力規約・環境の違いとモデル能力を切り分けられません。', 1350, 21, '#9c2733')
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output, quality=94)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--observation', type=Path, default=HERE/'piper_live_20261010/observation.json')
    parser.add_argument('--stats', type=Path, default=HERE/'action_interface_sources/MolmoAct2/norm_stats.json')
    parser.add_argument('--result', type=Path, default=HERE/'base_shadow/result.json')
    parser.add_argument('--output', type=Path, default=HERE/'base_shadow/audit.json')
    parser.add_argument('--publish-member')
    parser.add_argument('--base-url', default='http://100.64.0.1:8090')
    args = parser.parse_args()
    inputs = audit_input(args.observation, args.stats)
    summary = {'kind': 'piper_cartesian_shadow_independent_audit', 'hardware_actions': False,
               'dispatch_eligible': False, 'input': inputs, 'output': audit_results(args.result, inputs)}
    image = args.output.with_suffix('.jpg')
    render(summary, image)
    if args.publish_member:
        if not re.fullmatch(r'[A-Za-z0-9_-]+', args.publish_member):
            raise ValueError('Unsafe member')
        analysis = common.shared.discover_hub()/'state'/'analysis'
        folder = analysis/args.publish_member
        if not folder.is_dir() or folder.resolve().parent != analysis.resolve():
            raise ValueError('Invalid analysis folder')
        prefix = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-molmoact2-shadow-'+uuid.uuid4().hex[:8]
        base = args.base_url.rstrip('/')+'/analysis/'+args.publish_member+'/'+prefix
        summary['publication'] = {'image_url': base+'.jpg', 'audit_url': base+'.json'}
        common.shared.atomic_write(folder/(prefix+'.json'), (json.dumps(summary, indent=2)+'\n').encode())
        common.shared.atomic_write(folder/(prefix+'.jpg'), image.read_bytes())
    args.output.write_text(json.dumps(summary, indent=2, allow_nan=False)+'\n')
    print(json.dumps({'output': str(args.output), 'image': str(image), 'status': summary['output']['status'],
                      'state': inputs['state'], 'publication': summary.get('publication')}))


if __name__ == '__main__':
    main()
