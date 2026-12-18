"""Probe base MolmoAct2 Cartesian outputs on recorded Piper RGB/state.

Last checked: 2026-10-10. Explicit cross-embodiment hypotheses only: API-site
position, extrinsic xyz Euler orientation and measured opening are expressed in
a gravity-levelled frame. These are NOT verified franka_molmoact conventions.
No hardware access; results cannot authorize motion. The instruction contrast
tests whether even the proposed translation agrees with up/down/hold requests.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image

REVISION = 'e432d85f6e039edca44afb93c262f3084ab72a9c'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-dir', type=Path, required=True)
    parser.add_argument('--observation', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.model_dir.name != REVISION:
        raise ValueError('Use the pinned base checkpoint snapshot')
    from scipy.spatial.transform import Rotation
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor

    obs = json.loads(args.observation.read_text())
    state = obs['before']
    up = np.asarray(obs['profile']['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    forward = np.array([1., 0., 0.])
    forward -= np.dot(forward, up) * up
    if np.linalg.norm(forward) < 0.1:
        raise ValueError('Robot +x is too close to vertical for this declared hypothesis')
    forward /= np.linalg.norm(forward)
    robot_from_policy = np.column_stack([forward, np.cross(up, forward), up])
    position = robot_from_policy.T @ state['ee_translation_robot_m']
    orientation = robot_from_policy.T @ np.asarray(state['ee_rotation_matrix_robot_from_api_site'])
    euler = Rotation.from_matrix(orientation).as_euler('xyz')
    policy_state = np.r_[position, euler, state['gripper_ratio']].astype(np.float32)
    images = []
    input_records = []
    for camera, rotation in [('side', 90), ('overhead', 0)]:
        meta = next(item for item in obs['images'] if item['camera'] == camera)
        path = args.observation.parent / Path(meta['path']).name
        if hashlib.sha256(path.read_bytes()).hexdigest() != meta['sha256']:
            raise ValueError(f'Input hash changed: {camera}')
        im = Image.open(path).convert('RGB')
        if rotation:
            im = im.transpose(Image.Transpose.ROTATE_270)
        images.append(im)
        input_records.append({'camera': camera, 'raw_sha256': meta['sha256'],
                              'clockwise_rotation_deg': rotation, 'size_wh': list(im.size)})
    report = {'repo': 'allenai/MolmoAct2', 'revision': REVISION,
        'description': __doc__, 'hardware_actions': False, 'dispatch_eligible': False,
        'norm_tag': 'franka_molmoact', 'hypothetical_policy_state': policy_state.tolist(),
        'robot_from_policy_rotation': robot_from_policy.tolist(), 'images': input_records,
        'source_observation_sha256': hashlib.sha256(args.observation.read_bytes()).hexdigest(),
        'status': 'loading', 'results': []}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    def save():
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    save()
    processor = AutoProcessor.from_pretrained(str(args.model_dir), trust_remote_code=True,
        local_files_only=True, extra_special_tokens={})
    start = time.perf_counter()
    model = AutoModelForImageTextToText.from_pretrained(str(args.model_dir),
        trust_remote_code=True, local_files_only=True, dtype=torch.bfloat16).to('cuda').eval()
    report['load_seconds'] = time.perf_counter() - start
    report['gpu'] = torch.cuda.get_device_name(0)
    report['status'] = 'running'
    save()
    print('loaded', flush=True)
    tasks = [('up', 'Move the gripper straight upward by five centimeters, keeping it open.'),
             ('down', 'Move the gripper straight downward by five centimeters, keeping it open.'),
             ('hold', 'Keep the gripper at its current position without moving.')]
    for seed in [9120, 9121]:
        for name, task in tasks:
            torch.manual_seed(seed)
            torch.cuda.manual_seed_all(seed)
            torch.cuda.synchronize()
            start = time.perf_counter()
            with torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
                output = model.predict_action(processor=processor, images=images, task=task,
                    state=policy_state, norm_tag='franka_molmoact',
                    inference_action_mode='continuous', enable_depth_reasoning=False,
                    num_steps=10, normalize_language=True, enable_cuda_graph=False)
            torch.cuda.synchronize()
            raw = output.actions
            if torch.is_tensor(raw):
                raw = raw.detach().float().cpu().numpy()
            actions = np.asarray(raw, float)
            if actions.ndim == 3 and actions.shape[0] == 1:
                actions = actions[0]
            if actions.ndim != 2 or actions.shape[1] != 7:
                raise ValueError(f'Unexpected action shape: {actions.shape}')
            if not np.isfinite(actions).all():
                raise ValueError('Non-finite action')
            translation_prefixes = np.cumsum(actions[:, :3], axis=0)
            row = {'task_id': name, 'task': task, 'seed': seed,
                   'seconds': time.perf_counter() - start, 'actions': actions.tolist(),
                   'translation_prefixes_if_global_metric_delta': translation_prefixes.tolist(),
                   'conditional_vertical_sum_m': float(translation_prefixes[-1, 2]),
                   'conditional_total_translation_norm_m': float(np.linalg.norm(translation_prefixes[-1]))}
            report['results'].append(row)
            save()
            print(json.dumps({k: row[k] for k in ['task_id', 'seed', 'seconds', 'conditional_vertical_sum_m']}), flush=True)
    report['status'] = 'completed'
    report['peak_allocated_gib'] = torch.cuda.max_memory_allocated() / 2**30
    save()


if __name__ == '__main__':
    main()
