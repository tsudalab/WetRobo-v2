"""Small standard-library client; importing it never opens a serial device."""
from __future__ import annotations

import argparse
import copy
import json
import time
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class APIError(RuntimeError):
    pass


class Arm:
    def __init__(self, url='http://127.0.0.1:8091', timeout=10):
        self.url, self.timeout = url.rstrip('/'), timeout

    def call(self, path, body=None):
        data = None if body is None else json.dumps(body, allow_nan=False).encode()
        request = Request(self.url + '/v1/' + path, data=data,
                          headers={'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return json.load(response)
        except HTTPError as exc:
            raise APIError(f'HTTP {exc.code}: {exc.read().decode()}') from exc

    def state(self):
        return self.call('state')

    def observe(self):
        return self.call('observe', {})

    def knowhow(self, query, *, limit=4):
        """Local source retrieval only: no robot, network or LLM invocation."""
        from knowhow import retrieve
        return retrieve(query, limit=limit)

    def prepare_grasp(self, query='grasp', *, limit=4):
        """Fresh observation plus relevant Piper lessons in one caller round trip."""
        from knowhow import digest
        view = self.observe()
        view['image_sha256'] = {
            name: digest(item['path']) for name, item in view['images'].items()}
        view['knowhow'] = self.knowhow(query, limit=limit)
        view['judgment_fields'] = {
            'fingers': {name: {'placement': 'unknown', 'evidence': ''}
                        for name in ('left', 'right')},
            'target_in_gap': None, 'opposing_sides': None, 'target_moved': None,
            'bounded_trial_justified': None, 'depth_limitations': '',
        }
        return view

    def grasp_reviewed(self, view, judgment, *, idempotency_key, camera='wrist',
                       **options):
        """Evaluate current per-finger judgment, then contact-gated close/lift.

        The caller reviews the final pose. Any alignment must precede this
        observation; never move on an old image then reuse its contact review.
        This adds no automatic vision inference or hardware permission.
        """
        from grasp_review import evaluate
        if options.get('alignment'):
            raise ValueError('Align first, then prepare_grasp at the final pose')
        if options.get('wait') is False:
            raise ValueError('grasp_reviewed requires the terminal observation')
        decision = evaluate(view, judgment, self.state(), camera=camera,
                            now_s=time.time())
        if not decision['closure_candidate']:
            return {
                'status': 'review_required', 'dispatched': False,
                'contact_review': decision, 'overview': view.get('overview'),
                'object_lift_verified': False,
                'knowhow': self.knowhow('empty recovery per_finger contact', limit=2),
            }
        result = self.grasp_lift(idempotency_key=idempotency_key, **options)
        result['contact_review'] = decision
        result['dispatched'] = True
        return result

    def stop(self, reason='Client STOP'):
        return self.call('stop', {'reason': reason})

    def resume(self):
        """Clear STOP after a fresh scene review; never enables a disabled motor."""
        return self.call('resume', {})

    def preview(self, step):
        return self.call('preview', {'step': step})

    def job(self, job_id):
        return self.call('jobs/' + job_id)

    def run(self, steps, *, idempotency_key=None, wait=True, timeout=180):
        key = idempotency_key or uuid.uuid4().hex
        # No automatic transport retry. If a caller retries, it must use key.
        try:
            job = self.call('actions', {'steps': steps, 'idempotency_key': key})
        except Exception as exc:
            raise APIError(f'{exc}; retry only with the SAME idempotency_key={key}') from exc
        if not wait:
            return job
        deadline = time.monotonic() + timeout
        while job['status'] in ('queued', 'running'):
            if time.monotonic() >= deadline:
                raise TimeoutError(f'Job {job["id"]} may still be running. Query it or stop; do not resubmit.')
            time.sleep(.1)
            job = self.job(job['id'])
        return job

    def move_by(self, dx=0, dy=0, dz=0, **options):
        return self.run([{'op': 'move_by', 'dx': dx, 'dy': dy, 'dz': dz, **options}])

    def move_joints(self, delta_deg, **options):
        return self.run([{'op': 'move_joints', 'delta_deg': delta_deg, **options}])

    def grip(self, percent, **options):
        return self.run([{'op': 'grip', 'percent': percent, **options}])

    def phase(self, steps, *, idempotency_key, wait=True, timeout=180):
        """Run a reviewed phase and return one compact result for the caller.

        No intermediate image or model decision is requested. A terminal image
        is also collected if a contact/residual gate stops before the last step.
        This does not resume STOP or automatically retry a physical action.
        """
        steps = copy.deepcopy(steps)
        if not steps or steps[-1].get('op') != 'observe':
            steps.append({'op': 'observe'})
        job = self.run(steps, idempotency_key=idempotency_key, wait=wait, timeout=timeout)
        if not wait:
            return job
        observation = None
        if job.get('results') and job['results'][-1]['op'] == 'observe':
            observation = job['results'][-1]['result']
        if observation is None and job['status'] in ('completed', 'review_required', 'failed'):
            try:
                observation = self.observe()
            except Exception as exc:
                job['terminal_observation_error'] = str(exc)
        out = {
            'job_id': job['id'], 'idempotency_key': idempotency_key,
            'status': job['status'], 'elapsed_s': job.get('elapsed_s'),
            'error': job.get('error'), 'overview': (observation or {}).get('overview'),
            'depth_overview': (observation or {}).get('depth_overview'),
            'depth': (observation or {}).get('depth', {}),
            'state': (observation or {}).get('state', job.get('final_state')),
            'object_lift_verified': False,
            'steps': [
                {'op': item['op'], 'elapsed_s': item['elapsed_s'],
                 **{k: item['result'][k] for k in (
                     'result', 'contact_candidate', 'within_tolerance', 'residual_m',
                     'achieved_model_m', 'pitch_error_deg', 'report') if k in item['result']}}
                for item in job.get('results', [])
            ],
        }
        if 'terminal_observation_error' in job:
            out['observation_error'] = job['terminal_observation_error']
        # Bring the relevant Piper recovery lesson to the actual failed close.
        # A normal OPEN without contact does not trigger this.
        missed_close = any(
            i < len(steps) and steps[i].get('require_contact') is True
            and item['op'] == 'grip'
            and item['result'].get('contact_candidate') is False
            for i, item in enumerate(job.get('results', [])))
        if missed_close:
            try:
                out['knowhow'] = self.knowhow('empty recovery per_finger contact', limit=2)
            except Exception as exc:
                out['knowhow_error'] = str(exc)
        return out

    @staticmethod
    def _approach_steps(moves, tolerance_m):
        steps = copy.deepcopy(moves)
        if not isinstance(steps, list):
            raise ValueError('moves must be a list of reviewed move steps')
        for step in steps:
            if not isinstance(step, dict) or step.get('op') not in ('move_by', 'move_joints'):
                raise ValueError('Approach/alignment accepts only move_by or move_joints')
            if step.get('checkpoint'):
                raise ValueError('Use a separate phase for an intermediate checkpoint')
            if step['op'] == 'move_by':
                step.setdefault('max_passes', 1)
                step.setdefault('tolerance_m', tolerance_m)
        return steps

    def approach(self, moves, *, idempotency_key, open_percent=28, **run_options):
        """Open, execute coarse moves once each, observe only at the end."""
        steps = self._approach_steps(moves, .02)
        return self.phase([{'op': 'grip', 'percent': open_percent}, *steps],
                          idempotency_key=idempotency_key, **run_options)

    def grasp_lift(self, *, idempotency_key, alignment=None, close_percent=0,
                   lift_m=.035, tip_floor_z_m=None, speed_percent_s=2,
                   contact_preload_percent=.8, keep_pitch=False, **run_options):
        """Final alignment, contact-gated close, short lift, one observation.

        This is a grasp attempt, never an automatic claim of grasp success.
        Alignment and lift are reviewed relative robot-model motions.
        """
        if isinstance(lift_m, bool) or not isinstance(lift_m, (float, int)) or not .01 <= lift_m <= .05:
            raise ValueError('Trial lift_m must be 0.010..0.050')
        steps = self._approach_steps([] if alignment is None else alignment, .008)
        lift = {'op': 'move_by', 'dz': lift_m, 'max_passes': 1, 'tolerance_m': .008}
        if keep_pitch:
            lift['keep_pitch'] = keep_pitch
        if tip_floor_z_m is not None:
            lift['tip_floor_z_m'] = tip_floor_z_m
        steps.extend([
            {'op': 'grip', 'percent': close_percent, 'speed_percent_s': speed_percent_s,
             'contact_preload_percent': contact_preload_percent, 'require_contact': True},
            lift,
        ])
        return self.phase(steps, idempotency_key=idempotency_key, **run_options)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['state', 'observe', 'stop', 'resume', 'preview', 'run', 'job'])
    parser.add_argument('--url', default='http://127.0.0.1:8091')
    parser.add_argument('--json', help='Step for preview, or array of steps for run')
    parser.add_argument('--key')
    parser.add_argument('--job-id')
    parser.add_argument('--no-wait', action='store_true')
    args = parser.parse_args()
    arm = Arm(args.url)
    if args.command == 'run':
        if not args.key:
            parser.error('run requires --key for repeat-safe CLI calls')
        result = arm.run(json.loads(args.json), idempotency_key=args.key, wait=not args.no_wait)
    elif args.command == 'preview':
        result = arm.preview(json.loads(args.json))
    elif args.command == 'job':
        result = arm.job(args.job_id)
    else:
        result = getattr(arm, args.command)()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
