"""Selectable bench experiments, with incremental receipts and no default motion.

Created 2026-10-09. Checks fresh perception, current model overlay, and hover
planning; optionally measures an operator-verified empty gripper at verified
zero. No reach/zero/grasp execution is implemented: geometry concerns remain.
Last validation: test_bench_runner.py, live dark-frame quickcheck, offline suite.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

import numpy as np

from observation_gate import assess
from plan_contract import validate_ik
from bench_errors import Blocked

HERE = Path(__file__).resolve().parent
TASKS = [
    ('offline', '0', '模擬入力で現行hubと判定候補を比較。実機接続なし'),
    ('observe', '1', '最新画像の鮮度・明るさを確認。暗ければここで終了'),
    ('geometry', '2', '登録校正・現在の開口・工具overlayを保存。人が輪郭を確認'),
    ('plan', '3', 'フラスコ支持位置からhoverを計算しIK・経路を診断。動作なし'),
    ('baseline', '4', '空閉じ基準を測定。既定はpreview、実行にはzero・空確認・leaseが必要'),
    ('record', '5', '把持の実機試行結果を人の判定として記録。自動成功判定ではない'),
    ('decisions-capture', '6', 'Decision比較用の新規1画像を収集。ラベルはunknownから開始'),
    ('decisions', '7', '既存Decision APIで1画像を比較。既定は通信なし、--liveで最大2回'),
]


def plain(value):
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(type(value).__name__)


def save_json(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=plain,
                              allow_nan=False) + '\n')
    tmp.replace(path)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Receipt:
    def __init__(self, root, command):
        self.directory = root / (time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8])
        self.directory.mkdir(parents=True)
        self.data = dict(command=command, started_s=time.time(), status='running',
                         motion_ready=False, stages=[])
        self.save()

    def save(self):
        save_json(self.directory / 'result.json', self.data)

    def step(self, name, callback):
        start = time.monotonic()
        row = dict(stage=name, status='running')
        self.data['stages'].append(row)
        self.save()
        try:
            row['result'] = callback()
            row['status'] = 'passed'
        except Exception as exc:
            row.update(status='blocked' if isinstance(exc, Blocked) else 'error',
                       error=f'{type(exc).__name__}: {exc}')
            raise
        finally:
            row['elapsed_s'] = round(time.monotonic() - start, 3)
            self.save()


class HubBackend:
    def __init__(self, args, receipt):
        sys.path.insert(0, str(args.hub_root))
        from hub import clearance, directives, identity, objects, registry, vision
        from hub.motion import Arm
        self.c, self.d, self.i = clearance, directives, identity
        self.o, self.r, self.v, self.Arm = objects, registry, vision, Arm
        self.args, self.log = args, receipt
        self.frame = self.arm = self.hit = self.plane = None
        paths = [args.hub_root / 'hub' / f'{n}.py' for n in ('motion', 'clearance', 'vision')]
        paths += [args.hub_root / 'arms' / f'{args.arm}.json',
                  args.hub_root / 'registry/calibration' / f'{args.camera}.json']
        receipt.data['source_hashes'] = {str(p): sha(p) for p in paths if p.is_file()}
        receipt.data['runner_hash'] = sha(Path(__file__))
        receipt.data['camera'], receipt.data['arm'] = args.camera, args.arm
        receipt.save()

    def image(self, rgb, name):
        from PIL import Image
        path = self.log.directory / name
        Image.fromarray(rgb).save(path)
        member = self.i.current_member()
        if member:
            monitor = self.args.hub_root / 'state/analysis' / member
            monitor.mkdir(parents=True, exist_ok=True)
            (monitor / f'{self.log.directory.name}-{name}').write_bytes(path.read_bytes())
        return str(path)

    def observe(self):
        self.frame = self.v.snapshot(self.args.camera)
        report = assess(self.frame.rgb, self.frame.age_s)
        meta = json.loads((self.args.hub_root / 'state/frames' / f'{self.args.camera}.json').read_text())
        from PIL import Image
        upright = np.asarray(Image.fromarray(self.frame.rgb).rotate(
            -int(meta.get('display_rotated_cw_deg') or 0), expand=True))
        report['image'] = self.image(upright, 'observation.jpg')
        report['source_frame_s'] = self.frame.unix_s
        save_json(self.log.directory / 'observation.json', report)
        if not report['observation_usable']:
            raise Blocked('画像を利用できません: ' + ', '.join(report['reasons']) +
                          '。照明・遮蔽・配信を直して同じコマンドを再実行')
        return report

    def context(self):
        pending = self.d.live(self.i.current_member(), self.args.arm)
        if pending:
            save_json(self.log.directory / 'directives.json', pending)
            raise Blocked('未確認のlab directiveがあります。directives.jsonを読んでhubで確認してください')
        # Reject unavailable calibration before even querying the arm RPC.
        try:
            self.v.to_robot(self.args.camera, np.zeros((1, 3)))
        except PermissionError as exc:
            raise Blocked(f'カメラ校正を利用できません: {exc}。管理者による再校正が必要です') from exc
        # Token is explicitly empty: diagnostics cannot borrow a saved lease.
        self.arm = self.Arm(self.args.arm, token='')
        state = self.arm.state()
        profile = self.arm.profile
        save_json(self.log.directory / 'profile.json', profile)
        if not state['inside_workspace']:
            raise Blocked('実測姿勢がworkspace外です')
        q = self.arm.q()
        limits = self.arm.ik.model.jnt_range[self.arm.ik.dof_ids]
        if not np.isfinite(q).all() or np.any(q < limits[:, 0]) or np.any(q > limits[:, 1]):
            raise Blocked('実測関節がモデル範囲外です')
        return dict(state=state, profile_file='profile.json', calibration='accepted_by_hub')

    def geometry(self):
        output = self.c.overlay(self.arm, self.args.camera, rotations_deg=(0,))
        return dict(image=self.image(output, 'tool-overlay.jpg'),
                    measured_gripper_ratio=self.arm.gripper(),
                    jaw=self.c.jaw_point(self.arm),
                    verdict='needs_visual_review',
                    note='画像生成は工具一致の合格判定ではありません。開口を反映しないcheckerの既知課題も未解決')

    def detect(self):
        # Fresh capture immediately before segmentation; an old morning check is not reused.
        self.observe()
        self.plane = self.v.table_plane(self.frame)
        result = self.o.find(self.args.object, self.frame, self.plane)
        found = [x for x in result['found'] if x['accepted']]
        clean = [{k: v for k, v in hit.items() if not k.startswith('_')}
                 for hit in result['found']]
        save_json(self.log.directory / 'detections.json', clean)
        if len(found) != 1:
            raise Blocked(f'採用できる対象が{len(found)}個。対象同定を確認してください')
        self.hit = found[0]
        from io import BytesIO
        from PIL import Image
        overlay = self.v.overlay(self.frame, masks=[self.hit['_mask']],
            boxes=[self.hit['box_rgb_xyxy']], labels=[self.args.object],
            max_width=self.frame.rgb.shape[1])
        path = self.image(np.asarray(Image.open(BytesIO(overlay))), 'target-raw.jpg')
        return dict(target=self.args.object, detection=clean, image=path,
                    source_frame_s=self.frame.unix_s)

    def plan(self):
        import mink
        support = self.hit['measurement'].get('table_under_mask_centre_m')
        if support is None:
            raise Blocked('支持面位置が得られません。透明物体のdepth centroidで代用しません')
        support = self.v.to_robot(self.args.camera, np.asarray(support, float)[None])[0]
        up = np.asarray(self.arm.profile['frame']['vertical_m'], float)
        if not np.isfinite(up).all() or np.linalg.norm(up) < 1e-6:
            raise Blocked('有効な鉛直方向がありません')
        up /= np.linalg.norm(up)
        jaw = support + self.args.height_mm / 1000 * up
        target = self.c.grasp_target(self.arm, jaw.tolist())
        q, start = self.arm.q(), self.arm.ee()
        goal = np.asarray(target['ee_target_m'])
        delta = goal - start
        # Match the installed hub's first-pass compensation for diagnosis only.
        compensated = np.clip(start + np.array([
            delta[i] / max(self.arm._gain(i, delta[i] >= 0), .6) for i in range(3)]),
            self.arm.wmin, self.arm.wmax)
        pose = getattr(self.arm.rpc, f'get_{self.arm.side}_ee_pose')()
        self.arm.ik.update_configuration(q)
        solution, solved = self.arm.ik.solve_ik(
            mink.SE3.from_rotation_and_translation(pose.rotation(), compensated))
        checks = []
        try:
            validate_ik(q, solution, solved, self.arm.profile['driven_joints'], .01)
        except ValueError as exc:
            checks.append(str(exc))
        residual = float(np.linalg.norm(self.arm.fk(solution) - compensated))
        if not np.isfinite(residual) or residual > .005:
            checks.append('IK position residual exceeds diagnostic 5 mm tolerance')
        if not target['inside_workspace']:
            checks.append('Target outside workspace')
        # Avoid costly point-cloud segmentation when IK already rules out the candidate.
        path = None if checks else self.c.check_path(
            self.arm, [compensated.tolist()], camera=self.args.camera)
        if path is not None and not path['ok']:
            checks.append('Hub path check refused')
        report = dict(support_robot_m=support, hover_height_mm=self.args.height_mm,
                      target=target, compensated_flange_m=compensated,
                      ik_solved=bool(solved), ik_position_residual_mm=residual * 1000,
                      path=path, blockers=checks, motion_ready=False,
                      source_frame_s=self.frame.unix_s,
                      note='Hover candidate only, not measured grasp height. No execution endpoint; '
                           'geometry/open-finger/actual-trajectory review is still required')
        save_json(self.log.directory / 'plan.json', report)
        if checks:
            raise Blocked('; '.join(checks))
        return report

    def baseline(self):
        a = self.args
        # Preview is useful without authorizing any closure.
        if not a.execute:
            return dict(status='preview', cycles=a.cycles,
                        command='baseline --execute --empty-verified',
                        requires=['fresh usable image', 'operator verified empty gripper',
                                  'arm already at measured zero', 'own live hub lease'],
                        motion_ready=False)
        if not a.empty_verified:
            raise Blocked('空の顎を確認した場合だけ --empty-verified を指定してください')
        from hub import leases, armclient
        token = self.i.load_token(a.arm)
        if not token or not leases.check(a.arm, token):
            raise Blocked('自分の有効なleaseがありません。hub acquire_armで取得してください')
        measured = self.arm.q()
        profile = self.arm.profile
        driven = profile['driven_joints']
        if max(abs(measured[i] - profile['zero_q_rad'][i]) for i in driven) >= .02:
            raise Blocked('zero姿勢ではありません。既存hub手順で経路確認してzeroへ戻してください')
        arm = self.Arm(a.arm, token=token)
        rows = []
        self.log.data['gripper_commands_attempted'] = 0
        try:
            for cycle in range(a.cycles):
                if self.d.live(self.i.current_member(), a.arm):
                    raise Blocked('新しいlab directiveがあります')
                leases.renew(a.arm, token)
                self.observe()
                if np.max(np.abs(arm.q() - measured)) > .02:
                    raise Blocked('基準姿勢から変化しました')
                for name, ratio in [('open', float(profile['gripper']['open_ratio'])), ('close', 0.)]:
                    self.log.data['gripper_commands_attempted'] += 1
                    self.log.save()
                    result = arm.grip(ratio)
                    rows.append(dict(cycle=cycle, phase=name, result=result, unix_s=time.time()))
                    self.log.data['baseline_samples'] = rows
                    self.log.save()
                    if name == 'open' and abs(result['measured'] - ratio) > .05:
                        raise Blocked('開口指令に追従していません')
                    self.observe()
            # Normal completion leaves the verified empty gripper open.
            self.log.data['gripper_commands_attempted'] += 1
            self.log.save()
            final_open = arm.grip(float(profile['gripper']['open_ratio']))
            if abs(final_open['measured'] - profile['gripper']['open_ratio']) > .05:
                raise Blocked('終了時の開口が確認できません')
        except BaseException:
            armclient.stop(a.arm, reason='baseline measurement interrupted or failed')
            raise
        closed = np.array([r['result']['measured'] for r in rows if r['phase'] == 'close'])
        return dict(samples=rows, empty_closed_median=float(np.median(closed)),
                    empty_closed_min=float(closed.min()), empty_closed_max=float(closed.max()),
                    final_open=final_open,
                    note='Descriptive empty baseline only; no automatic grasp threshold fitted. '
                         'Caller lease remains owned by caller; release through hub when finished')


def diagnostics(backend, receipt, command):
    receipt.step('observe', backend.observe)
    if command == 'observe':
        return
    receipt.step('context', backend.context)
    if command in ('quickcheck', 'geometry'):
        receipt.step('geometry', backend.geometry)
    if command in ('quickcheck', 'plan'):
        receipt.step('detect', backend.detect)
        receipt.step('plan', backend.plan)
    if command == 'baseline':
        receipt.step('baseline', backend.baseline)


def summarize(root):
    reports, errors = [], []
    for path in sorted(root.glob('*/result.json')):
        try:
            data = json.loads(path.read_text())
            reports.append(dict(path=str(path), **data))
        except (OSError, ValueError) as exc:
            errors.append(dict(path=str(path), error=str(exc)))
    trials = [r for r in reports if r.get('command') == 'record' and r.get('status') == 'recorded']
    groups = {}
    for r in trials:
        t = r['trial']
        key = (t['policy'], t['verifier'], t['condition'])
        group = groups.setdefault(key, [])
        group.append(t)
    aggregate = []
    for key, entries in groups.items():
        counts = Counter(t['outcome'] for t in entries)
        successes = sum(t['outcome'] == 'success' for t in entries)
        first = sum(t['outcome'] == 'success' and t['attempts'] == 1 for t in entries)
        aggregate.append(dict(policy=key[0], verifier=key[1], condition=key[2], n=len(entries),
            outcomes=dict(counts), first_attempt_successes=first, eventual_successes=successes,
            interventions=sum(t['interventions'] for t in entries),
            median_elapsed_s=float(np.median([t['elapsed_s'] for t in entries])),
            note='Operator-labelled episodes; unknown remains in denominator. Small-sample descriptive statistics.'))
    return dict(runs=len(reports), last_runs=reports[-5:], trial_groups=aggregate, invalid_records=errors)


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, default=Path(os.environ.get('WETROBO_HUB_ROOT',
                   '/home/user/src/google/wetrobo-hub')))
    p.add_argument('--runs', type=Path, default=HERE / 'runs')
    p.add_argument('--arm', default='arm1')
    p.add_argument('--camera', default='side')
    sub = p.add_subparsers(dest='command', required=True)
    for name in ['list', 'summary', 'observe', 'geometry', 'offline', 'decisions-capture']:
        sub.add_parser(name)
    d = sub.add_parser('decisions')
    d.add_argument('--data', type=Path, default=HERE.parent / 'decisions_api/evaluation_data')
    d.add_argument('--frame-id', default='side_000')
    d.add_argument('--modes', default='upright,crop')
    d.add_argument('--live', action='store_true')
    d.add_argument('--max-calls', type=int, default=2)
    d.add_argument('--budget-usd', type=float, default=.10)
    d.add_argument('--resume', type=Path, help='Previous decisions output directory, not the bench run root')
    for name in ['quickcheck', 'plan']:
        q = sub.add_parser(name)
        q.add_argument('--object', default='culture_flask')
        q.add_argument('--height-mm', type=float, default=150.,
                       help='Diagnostic hover height above measured support; not a grasp height')
    b = sub.add_parser('baseline')
    b.add_argument('--execute', action='store_true')
    b.add_argument('--empty-verified', action='store_true')
    b.add_argument('--cycles', type=int, default=3)
    t = sub.add_parser('record')
    t.add_argument('--episode', required=True, help='Unique physical trial ID; duplicate records are refused')
    t.add_argument('--policy', required=True, help='Frozen policy file; SHA256 is recorded')
    t.add_argument('--verifier', required=True, help='Frozen evaluation specification file')
    t.add_argument('--condition', required=True)
    t.add_argument('--outcome', choices=['success', 'failure', 'unknown'], required=True)
    t.add_argument('--attempts', type=int, required=True)
    t.add_argument('--elapsed-s', type=float, required=True)
    t.add_argument('--interventions', type=int, default=0)
    t.add_argument('--evidence', type=Path, required=True, help='Existing image/log from the trial')
    t.add_argument('--note', required=True)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command == 'list':
        for name, priority, description in TASKS:
            print(f'{priority}. {name:10s} {description}')
        print('最初は quickcheck。読み取り検査は常に新しい画像で実行。summaryで過去結果を確認。')
        return 0
    if args.command == 'summary':
        print(json.dumps(summarize(args.runs), ensure_ascii=False, indent=2))
        return 0
    receipt = Receipt(args.runs, args.command)
    code = 0
    try:
        if args.command in ('plan', 'quickcheck'):
            if not np.isfinite(args.height_mm) or args.height_mm <= 0:
                raise Blocked('hover height must be finite and positive')
        if args.command == 'baseline' and not 1 <= args.cycles <= 10:
            raise Blocked('cycles must be between 1 and 10')
        if args.command == 'decisions':
            from decisions_adapter import compare
            receipt.step('decisions', lambda: compare(args, args.resume or receipt.directory / 'decisions'))
        elif args.command == 'decisions-capture':
            from decisions_adapter import capture
            receipt.step('decisions-capture', lambda: capture(args, receipt.directory / 'data'))
        elif args.command == 'offline':
            def offline():
                commands = [
                    [sys.executable, str(HERE / 'offline_probe.py'), '--hub-root', str(args.hub_root),
                     '--output', str(receipt.directory / 'offline.json')],
                    [sys.executable, '-m', 'unittest', 'discover', '-s', str(HERE), '-p', 'test_*.py', '-v'],
                    [sys.executable, '-m', 'unittest', 'discover', '-s',
                     str(HERE.parent / 'decisions_api'), '-p', 'test_*.py', '-v']]
                for i, cmd in enumerate(commands):
                    result = subprocess.run(cmd, text=True, capture_output=True, timeout=120)
                    (receipt.directory / f'offline-{i}.log').write_text(result.stdout + result.stderr)
                    if result.returncode:
                        raise RuntimeError(f'offline-{i}.log failed')
                return dict(commands_passed=len(commands), hardware_commands=0)
            receipt.step('offline', offline)
        elif args.command == 'record':
            if not args.episode.strip():
                raise Blocked('episode ID is required')
            for past in args.runs.glob('*/result.json'):
                data = json.loads(past.read_text())
                if data.get('status') == 'recorded' and data.get('trial', {}).get('episode') == args.episode:
                    raise Blocked('This episode is already recorded; do not count a physical trial twice')
            if args.attempts < 1 or args.interventions < 0 or not np.isfinite(args.elapsed_s) or args.elapsed_s <= 0:
                raise Blocked('attempts/elapsed/interventions are invalid')
            if not args.note.strip():
                raise Blocked('A meaningful note is required')
            for path in [Path(args.policy), Path(args.verifier), args.evidence]:
                if not path.is_file():
                    raise Blocked(f'Missing file: {path}')
            shutil.copyfile(args.policy, receipt.directory / 'policy-source.txt')
            shutil.copyfile(args.verifier, receipt.directory / 'verifier-source.txt')
            evidence_copy = receipt.directory / ('evidence' + args.evidence.suffix)
            shutil.copyfile(args.evidence, evidence_copy)
            receipt.data['trial'] = dict(
                episode=args.episode,
                policy=sha(receipt.directory / 'policy-source.txt'),
                verifier=sha(receipt.directory / 'verifier-source.txt'),
                condition=args.condition, outcome=args.outcome, attempts=args.attempts,
                elapsed_s=args.elapsed_s, interventions=args.interventions,
                evidence=str(evidence_copy), evidence_sha256=sha(evidence_copy),
                original_evidence=str(args.evidence.resolve()),
                note=args.note, label_source='operator',
                policy_path=str(Path(args.policy).resolve()), verifier_path=str(Path(args.verifier).resolve()))
        else:
            backend = HubBackend(args, receipt)
            diagnostics(backend, receipt, args.command)
        receipt.data['status'] = 'recorded' if args.command == 'record' else 'completed'
    except (Exception, KeyboardInterrupt) as exc:
        code = 2 if isinstance(exc, Blocked) else 1
        receipt.data.update(status='blocked' if code == 2 else 'error',
                            error=f'{type(exc).__name__}: {exc}')
    finally:
        receipt.data['elapsed_s'] = round(time.time() - receipt.data['started_s'], 3)
        receipt.save()
    next_step = ('失敗した段階を修正して同じコマンドを再実行。詳細はresult.json'
                 if code else {'observe': '次は geometry または quickcheck',
                               'geometry': 'tool-overlay.jpgを確認。次は plan',
                               'quickcheck': '工具overlayとplan.jsonを確認。把持実行は未配備',
                               'plan': 'plan.jsonを確認。診断成功を実行許可に流用しない',
                               'baseline': 'baseline結果を確認。previewなら実行条件を準備',
                               'record': 'summaryで条件別の試行集計を確認',
                               'decisions': 'decisions.jsonで比較。実通信は--live、途中再開は--resumeで同じ出力先',
                               'decisions-capture': '新画像とreview_labels.jsonを確認し、decisions --dataに出力dataを指定',
                               'offline': '次は照明復帰後に quickcheck'}[args.command])
    print(json.dumps(dict(run=str(receipt.directory), status=receipt.data['status'],
                         error=receipt.data.get('error'), motion_ready=False,
                         next=next_step),
                     ensure_ascii=False, indent=2))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
