"""Local JSON API: persistent serial/cameras, deterministic actions, durable jobs."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import signal
import threading
import time
import uuid

import guarded_so101 as g
from api_runtime import HardwareSession, validate_steps, validate_step
from api_cameras import Cameras


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False))
    temporary.replace(path)


class Busy(RuntimeError):
    pass


class Service:
    def __init__(self, session, cameras, root):
        self.session, self.cameras = session, cameras
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='so101-action')
        self.jobs = {}
        self.keys = {}
        self.active = None
        self.reserved = False
        self.stop_generation = 0
        self.closing = False
        for path in self.root.glob('*.json'):
            job = json.loads(path.read_text())
            if job['status'] in ('queued', 'running'):
                job.update(status='interrupted', error='Previous server ended; command will not replay')
                atomic_json(path, job)
            self.jobs[job['id']] = job
            self.keys[job['idempotency_key']] = job['id']

    def persist(self, job):
        atomic_json(self.root / f'{job["id"]}.json', job)

    def job(self, job_id):
        with self.lock:
            if job_id not in self.jobs:
                raise KeyError(job_id)
            return copy.deepcopy(self.jobs[job_id])

    def submit(self, steps, key):
        steps = validate_steps(steps)
        if not isinstance(key, str) or not 1 <= len(key) <= 128:
            raise ValueError('A stable idempotency_key of 1..128 characters is required')
        signature = hashlib.sha256(json.dumps(steps, sort_keys=True, allow_nan=False).encode()).hexdigest()
        with self.lock:
            if key in self.keys:
                old = self.jobs[self.keys[key]]
                if old['request_sha256'] != signature:
                    raise ValueError('Idempotency key was already used for a different request')
                return copy.deepcopy(old)
            if self.closing or self.active is not None or self.reserved:
                raise Busy('An action is already running or the server is closing')
            g.check_stop()
            job = {'id': uuid.uuid4().hex, 'idempotency_key': key, 'request_sha256': signature,
                   'steps': steps, 'status': 'queued', 'submitted_unix_s': time.time(),
                   'results': []}
            self.persist(job)  # Recorded before any hardware action; no timeout replay.
            self.jobs[job['id']] = job
            self.keys[key] = job['id']
            self.active = job['id']
            self.executor.submit(self._run, job['id'])
            return copy.deepcopy(job)

    def _run(self, job_id):
        with self.lock:
            job = self.jobs[job_id]
            job.update(status='running', started_unix_s=time.time())
            self.persist(job)
        began = time.monotonic()
        outcome = {'status': 'completed'}
        try:
            for index, step in enumerate(job['steps']):
                g.check_stop()
                start = time.monotonic()
                result = (self.cameras.capture(self.session.state) if step['op'] == 'observe'
                          else self.session.execute(step))
                item = {'index': index, 'op': step['op'], 'elapsed_s': time.monotonic() - start,
                        'result': result}
                with self.lock:
                    job['results'].append(item)
                    self.persist(job)
                g.check_stop()
                needs_review = (step.get('checkpoint', False)
                                or (step.get('require_contact', False)
                                    and not result.get('contact_candidate', False))
                                or result.get('within_tolerance') is False)
                if needs_review:
                    outcome.update(status='review_required', next_step_index=index + 1)
                    break
        except BaseException as exc:
            outcome.update(status='failed', error=f'{type(exc).__name__}: {exc}')
            report = getattr(exc, 'report', None)
            if report:
                outcome['controller_report'] = report.get('report')
            self.stop(f'API action {job_id} stopped: {exc}')
        finally:
            try:
                outcome['final_state'] = self.session.state()
            except Exception as exc:
                outcome.update(state_error=str(exc), status='failed')
                self.stop(f'API feedback unavailable: {exc}')
            with self.lock:
                job.update(**outcome, finished_unix_s=time.time(), elapsed_s=time.monotonic() - began)
                self.persist(job)
                self.active = None

    def stop(self, reason='API STOP'):
        # Independent of the action executor and hardware mutex. The active
        # controller checks this between feedback and each new goal.
        with self.lock:
            self.stop_generation += 1
            (g.ROOT / 'STOP').write_text(str(reason)[:1000] + '\n')
            return {'stopped': True, 'active_job': self.active, 'torque_disabled': False}

    @contextmanager
    def reservation(self):
        with self.lock:
            if self.active is not None or self.closing or self.reserved:
                raise Busy('Operation requires an idle session')
            self.reserved = True
            generation = self.stop_generation
        try:
            yield generation
        finally:
            with self.lock:
                self.reserved = False

    def resume(self):
        with self.reservation() as generation:
            def clear():
                with self.lock:
                    if generation != self.stop_generation or self.closing:
                        raise g.GuardStop('A newer STOP arrived during resume')
                    (g.ROOT / 'STOP').unlink(missing_ok=True)
            return self.session.resume(clear_stop=clear)

    def preview(self, step):
        validate_step(step)
        with self.reservation():
            return self.session.preview(step)

    def state(self):
        state = self.session.state()
        with self.lock:
            state['active_job'] = self.active
        return state

    def observe(self):
        with self.reservation():
            return self.cameras.capture(self.session.state)

    def close(self):
        self.stop('API server shutdown; holding torque preserved')
        with self.lock:
            self.closing = True
        self.executor.shutdown(wait=True, cancel_futures=False)
        self.cameras.close()
        self.session.close()


def handler_for(service):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, status, content):
            data = json.dumps(content, allow_nan=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass  # An accepted action remains discoverable by its idempotency key.

        def body(self):
            if self.headers.get('Origin'):
                raise ValueError('Browser-origin requests are not accepted by the local robot API')
            if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
                raise ValueError('Content-Type must be application/json')
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 65536:
                raise ValueError('JSON body must be 1..65536 bytes')
            self.connection.settimeout(5)
            def reject_constant(value):
                raise ValueError(f'Non-finite JSON constant: {value}')
            value = json.loads(self.rfile.read(length), parse_constant=reject_constant)
            if not isinstance(value, dict):
                raise ValueError('JSON body must be an object')
            return value

        def do_GET(self):
            try:
                if self.path == '/v1/state':
                    self.reply(200, service.state())
                elif self.path.startswith('/v1/jobs/'):
                    self.reply(200, service.job(self.path.removeprefix('/v1/jobs/')))
                elif self.path == '/v1/capabilities':
                    self.reply(200, {
                        'api': 'so101-native-v1', 'units': {'joints': 'degrees', 'gripper': 'percent',
                                                          'translation': 'robot_model metres'},
                        'operations': ['move_joints', 'move_by', 'grip', 'observe'],
                        'move_by_keep_pitch': True,
                        'persistent_serial': True, 'persistent_rgb_cameras': True,
                        'automatic_torque_enable': False, 'object_grasp_verification': False,
                        'limits': {'relative_action_clipping': None, 'joint_segment_deg': 24,
                                   'wrist_roll_segment_deg': 45, 'cartesian_operation_m': .08},
                        'known_issue': 'Positive wrist roll near -96 degrees remains blocked',
                        'note': 'Use POST /v1/preview, /v1/actions, /v1/observe, /v1/stop, /v1/resume'})
                else:
                    self.reply(404, {'error': 'Unknown endpoint'})
            except KeyError:
                self.reply(404, {'error': 'Unknown job'})
            except Exception as exc:
                self.reply(503, {'error': str(exc)})

        def do_POST(self):
            try:
                body = self.body()
                if self.path == '/v1/actions':
                    self.reply(202, service.submit(body.get('steps'), body.get('idempotency_key')))
                elif self.path == '/v1/stop':
                    self.reply(200, service.stop(body.get('reason', 'API STOP')))
                elif self.path == '/v1/resume':
                    self.reply(200, service.resume())
                elif self.path == '/v1/preview':
                    self.reply(200, service.preview(body.get('step')))
                elif self.path == '/v1/observe':
                    self.reply(200, service.observe())
                else:
                    self.reply(404, {'error': 'Unknown endpoint'})
            except (Busy, g.GuardStop) as exc:
                self.reply(409, {'error': str(exc)})
            except (ValueError, TypeError, KeyError) as exc:
                self.reply(400, {'error': str(exc)})
            except Exception as exc:
                self.reply(503, {'error': f'{type(exc).__name__}: {exc}'})
    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8091)
    parser.add_argument('--no-cameras', action='store_true', help='Diagnostics only')
    parser.add_argument('--thermal-monitor', choices=['temperature', 'firmware'], default='firmware')
    args = parser.parse_args()
    session = HardwareSession(args.thermal_monitor).open()
    cameras = service = server = None
    try:
        cameras = Cameras(g.ROOT / 'observations', devices={} if args.no_cameras else None)
        service = Service(session, cameras, g.ROOT / 'api-jobs')
        server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(service))
        server.daemon_threads = True
    except BaseException:
        if service is not None:
            service.close()
        else:
            if cameras is not None:
                cameras.close()
            session.close()
        raise
    def shutdown(*_):
        service.stop('API server termination requested')
        threading.Thread(target=server.shutdown, daemon=True).start()
    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)
    print(json.dumps({'ready': True, 'url': f'http://127.0.0.1:{args.port}',
                      'pid_file': str(g.ROOT / 'api.pid'), 'stopped': (g.ROOT / 'STOP').exists()}),
          flush=True)
    import os
    (g.ROOT / 'api.pid').write_text(str(os.getpid()))
    try:
        server.serve_forever(poll_interval=.1)
    finally:
        server.server_close()
        service.close()
        (g.ROOT / 'api.pid').unlink(missing_ok=True)


if __name__ == '__main__':
    main()
