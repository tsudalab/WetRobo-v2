"""API regression tests. No serial device or physical camera is opened."""
from argparse import Namespace
import copy
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import guarded_so101 as g
import move_compliant
import gripper_contact
from api_runtime import HardwareSession, solve_translation, validate_steps
from api_server import Service, Busy, handler_for
from api_client import Arm, APIError
from api_cameras import Camera
from http.server import ThreadingHTTPServer
from control_policy import make_robot_config


class FakeSession:
    def __init__(self):
        self.calls = []
        self.entered = threading.Event()
        self.release = threading.Event()
        self.block = False
        self.failure = False
        self.result = {'result': 'test motion completed'}

    def execute(self, step):
        self.calls.append(step)
        self.entered.set()
        while self.block and not self.release.wait(.005):
            g.check_stop()
        g.check_stop()
        if self.failure:
            raise g.GuardStop('injected hardware fault')
        return copy.deepcopy(self.result)

    def state(self):
        return {'position': {}, 'age_s': 0, 'stopped': (g.ROOT / 'STOP').exists()}

    def resume(self, clear_stop=None):
        self.entered.set()
        if self.block:
            self.release.wait(2)
        clear_stop()
        return {'resumed': True}

    def preview(self, step):
        return {'preview': True, 'writes': False, 'step': step}

    def close(self):
        pass


class FakeCameras:
    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.block = False

    def capture(self, state_reader):
        self.entered.set()
        if self.block:
            self.release.wait(2)
        return {'state': state_reader()}

    def close(self):
        pass


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(g, 'ROOT', Path(self.temp.name))
        self.patch.start()
        self.session, self.cameras = FakeSession(), FakeCameras()
        self.service = Service(self.session, self.cameras, g.ROOT / 'jobs')
        self.step = {'op': 'grip', 'percent': 20}

    def tearDown(self):
        self.session.release.set()
        self.cameras.release.set()
        self.service.close()
        self.patch.stop()
        self.temp.cleanup()

    def wait(self, job_id):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            job = self.service.job(job_id)
            if job['status'] not in ('queued', 'running'):
                return job
            time.sleep(.005)
        self.fail('Job did not terminate')

    def test_batch_executes_without_intermediate_client_calls(self):
        job = self.service.submit([self.step, self.step, {'op': 'observe'}], 'batch')
        done = self.wait(job['id'])
        self.assertEqual(done['status'], 'completed')
        self.assertEqual(len(self.session.calls), 2)
        self.assertEqual(len(done['results']), 3)
        self.assertIn('final_state', done)

    def test_invalid_later_step_prevents_all_motion(self):
        for bad in [{'op': 'oops'}, {'op': 'grip', 'percent': float('nan')},
                    {'op': 'move_by', 'dx': 1}, {'op': 'move_by', 'max_passes': True},
                    {'op': 'move_by', 'dz': .01, 'keep_pitch': 'yes'},
                    {'op': 'grip', 'percent': 20, 'force': 999}]:
            with self.assertRaises(ValueError):
                self.service.submit([self.step, bad], 'invalid')
        self.assertEqual(self.session.calls, [])

    def test_idempotency_and_busy_do_not_queue_extra_motion(self):
        self.session.block = True
        job = self.service.submit([self.step], 'same')
        self.assertTrue(self.session.entered.wait(1))
        self.assertEqual(self.service.submit([self.step], 'same')['id'], job['id'])
        with self.assertRaises(ValueError):
            self.service.submit([{'op': 'grip', 'percent': 10}], 'same')
        with self.assertRaises(Busy):
            self.service.submit([self.step], 'another')
        self.session.release.set()
        self.wait(job['id'])
        self.assertEqual(len(self.session.calls), 1)
        self.assertEqual(self.service.submit([self.step], 'same')['id'], job['id'])
        self.assertEqual(len(self.session.calls), 1)

    def test_stop_interrupts_active_job_and_aborts_remaining_steps(self):
        self.session.block = True
        job = self.service.submit([self.step, self.step], 'stop')
        self.assertTrue(self.session.entered.wait(1))
        start = time.monotonic()
        self.service.stop()
        self.assertLess(time.monotonic() - start, .1)
        done = self.wait(job['id'])
        self.assertEqual(done['status'], 'failed')
        self.assertEqual(len(self.session.calls), 1)
        self.assertTrue((g.ROOT / 'STOP').exists())

    def test_stop_cancels_accepted_but_not_started_job(self):
        gate = threading.Event()
        self.service.executor.submit(gate.wait, 1)
        job = self.service.submit([self.step], 'queued')
        self.service.stop()
        gate.set()
        self.assertEqual(self.wait(job['id'])['status'], 'failed')
        self.assertFalse(self.session.calls)

    def test_stop_is_not_blocked_by_camera_capture(self):
        self.cameras.block = True
        worker = threading.Thread(target=self.service.observe)
        worker.start()
        self.assertTrue(self.cameras.entered.wait(1))
        start = time.monotonic()
        self.service.stop()
        self.assertLess(time.monotonic() - start, .1)
        self.cameras.release.set()
        worker.join(1)

    def test_new_stop_cannot_be_erased_by_inflight_resume(self):
        self.service.stop()
        self.session.block = True
        errors = []
        def resume():
            try:
                self.service.resume()
            except Exception as exc:
                errors.append(exc)
        worker = threading.Thread(target=resume)
        worker.start()
        self.assertTrue(self.session.entered.wait(1))
        self.service.stop('newer STOP')
        self.session.release.set()
        worker.join(1)
        self.assertIsInstance(errors[0], g.GuardStop)
        self.assertIn('newer STOP', (g.ROOT / 'STOP').read_text())

    def test_contact_requirement_and_checkpoint_stop_batch(self):
        for key, step in [('contact', {**self.step, 'require_contact': True}),
                          ('checkpoint', {**self.step, 'checkpoint': True})]:
            done = self.wait(self.service.submit([step, self.step], key)['id'])
            self.assertEqual(done['status'], 'review_required')
            self.assertEqual(len(done['results']), 1)
            self.assertEqual(done['next_step_index'], 1)

    def test_fault_is_latched_and_later_step_not_run(self):
        self.session.failure = True
        done = self.wait(self.service.submit([self.step, self.step], 'fault')['id'])
        self.assertEqual(done['status'], 'failed')
        self.assertEqual(len(self.session.calls), 1)
        with self.assertRaises(g.GuardStop):
            self.service.submit([self.step], 'after-fault')

    def test_restart_keeps_idempotency_and_never_replays_interrupted_job(self):
        done = self.wait(self.service.submit([self.step], 'persisted')['id'])
        path = g.ROOT / 'jobs' / f'{done["id"]}.json'
        saved = json.loads(path.read_text())
        saved['status'] = 'running'  # Simulate a process that died after admission.
        path.write_text(json.dumps(saved))
        other = Service(self.session, self.cameras, g.ROOT / 'jobs')
        try:
            duplicate = other.submit([self.step], 'persisted')
            self.assertEqual(duplicate['status'], 'interrupted')
            self.assertEqual(len(self.session.calls), 1)
        finally:
            other.close()

    def test_http_client_roundtrip_and_rejection(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(self.service))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        arm = Arm(f'http://127.0.0.1:{server.server_port}')
        try:
            self.assertFalse(arm.state()['stopped'])
            done = arm.run([self.step], idempotency_key='http')
            self.assertEqual(done['status'], 'completed')
            self.assertEqual(len(self.session.calls), 1)
            self.assertTrue(arm.stop()['stopped'])
            with self.assertRaises(APIError):
                arm.run([self.step], idempotency_key='blocked')
        finally:
            server.shutdown()
            server.server_close()
            thread.join(1)


class VirtualBus:
    """Deterministic immediate-following bus; uses production encoder conversions."""
    is_connected = True
    is_calibrated = True

    def __init__(self, real_bus, positions):
        self.real = real_bus
        self.motors = real_bus.motors
        self._id_to_name = real_bus._id_to_name
        self._normalize = real_bus._normalize
        self._unnormalize = real_bus._unnormalize
        self.packet_handler = SimpleNamespace(_recent_read_packets=[])
        self.writes = []
        self.raw = self._unnormalize({self.motors[n].id: v for n, v in positions.items()})
        self.values = {
            'Lock': 1, 'Phase': 12, 'Status': 0, 'Torque_Enable': 1,
            'P_Coefficient': 16, 'D_Coefficient': 32, 'I_Coefficient': 0,
            'Integral_Limit': 0, 'Goal_Velocity': 0, 'Acceleration': 0,
            'Operating_Mode': 0, 'Protection_Current': 250, 'Overload_Torque': 25,
            'Torque_Limit': 500, 'Max_Temperature_Limit': 70, 'Min_Voltage_Limit': 40,
            'Max_Voltage_Limit': 140, 'Unloading_Condition': 44}
        self.reg = {r: dict.fromkeys(g.NAMES, v) for r, v in self.values.items()}

    def connect(self):
        raise AssertionError('Persistent controller must not connect again')

    def disconnect(self, **_):
        raise AssertionError('Persistent controller must not disconnect')

    def read(self, register, name, normalize=False):
        if register in ('Present_Position', 'Goal_Position'):
            return self.raw[self.motors[name].id]
        return self.reg[register][name]

    def sync_read(self, register, normalize=False):
        return {n: self.read(register, n, normalize=normalize) for n in g.NAMES}

    def write(self, register, name, value, normalize=False):
        self.writes.append((register, name, value))
        if register == 'Goal_Position':
            self.raw[self.motors[name].id] = value
        else:
            self.reg[register][name] = value

    def sync_write(self, register, values, normalize=True):
        raw = self._unnormalize({self.motors[n].id: v for n, v in values.items()}) if normalize else {
            self.motors[n].id: v for n, v in values.items()}
        for motor_id, value in raw.items():
            self.write(register, self._id_to_name(motor_id), value)

    def feedback(self, *_):
        return {field: ({n: self.raw[self.motors[n].id] for n in g.NAMES}
                        if field in ('Present_Position', 'Feedback_Goal_Position')
                        else dict.fromkeys(g.NAMES, value))
                for field, value in [('Present_Position', 0), ('Feedback_Goal_Position', 0),
                                     ('Present_Velocity', 0), ('Present_Load', 0),
                                     ('Present_Current', 0), ('Status', 0), ('Moving', 0),
                                     ('Present_Voltage', 120), ('Present_Temperature', 30)]}


class ControllerReuseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kin = g.RobotKinematics(g.URDF, joint_names=g.NAMES[:-1])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root_patch = patch.object(g, 'ROOT', Path(self.temp.name))
        self.root_patch.start()
        robot = g.SOFollower(make_robot_config(port='/dev/null', id='my_awesome_follower_arm',
                                              use_degrees=True, cameras={}))
        self.q = dict(zip(g.NAMES, [34.5, 18.46, -31.65, 85.71, -111, 27.4]))
        self.bus = VirtualBus(robot.bus, self.q)
        robot.bus = self.bus
        self.session = SimpleNamespace(robot=robot, kin=self.kin, record_feedback=lambda data: None)
        self.clock_value = 0
        self.clock = SimpleNamespace(monotonic=lambda: self.clock_value, time=time.time,
                                     time_ns=time.time_ns, sleep=self.advance)

    def advance(self, seconds):
        self.clock_value += max(.001, seconds)

    def tearDown(self):
        self.root_patch.stop()
        self.temp.cleanup()

    def test_existing_motion_loop_reuses_connection_and_restores_gains(self):
        args = Namespace(delta='{"shoulder_lift": -4}', execute=True, simultaneous=True,
                         tip_floor_z_m=.08, thermal_monitor='firmware')
        with patch.object(g, 'read_feedback', side_effect=self.bus.feedback), \
                patch.object(move_compliant, 'time', self.clock):
            result = move_compliant.run(args, self.session)
        self.assertIn('completed', result['result'])
        self.assertLess(result['final']['shoulder_lift'], self.q['shoulder_lift'] - 3.8)
        self.assertEqual(self.bus.reg['P_Coefficient']['shoulder_lift'], 16)
        self.assertEqual(self.bus.reg['Goal_Velocity']['shoulder_lift'], 0)
        self.assertTrue(all(r not in ('Torque_Enable', 'Lock', 'Protection_Current')
                            for r, _, _ in self.bus.writes))

    def test_existing_gripper_loop_reuses_connection_and_preserves_arm(self):
        args = Namespace(percent=20, execute=True, resume_gripper=False,
                         speed_percent_s=8, contact_preload_percent=.8, thermal_monitor='firmware')
        with patch.object(g, 'read_feedback', side_effect=self.bus.feedback), \
                patch.object(gripper_contact, 'time', self.clock):
            result = gripper_contact.run(args, self.session)
        self.assertIn('target reached', result['result'])
        self.assertTrue(all(n == 'gripper' for _, n, _ in self.bus.writes))
        self.assertTrue(all(r != 'Torque_Enable' for r, _, _ in self.bus.writes))

    def test_stop_after_feedback_does_not_send_another_motion_goal(self):
        calls = 0
        def feedback(*_):
            nonlocal calls
            calls += 1
            if calls == 3:
                (g.ROOT / 'STOP').write_text('test stop')
            return self.bus.feedback()
        args = Namespace(delta='{"shoulder_lift": -4}', execute=True, simultaneous=True,
                         tip_floor_z_m=.08, thermal_monitor='firmware')
        with patch.object(g, 'read_feedback', side_effect=feedback), \
                patch.object(move_compliant, 'time', self.clock):
            with self.assertRaises(g.GuardStop):
                move_compliant.run(args, self.session)
        goals = [value for reg, _, value in self.bus.writes if reg == 'Goal_Position']
        # First trajectory sample plus the failure's measured holding goal only.
        self.assertEqual(len(goals), 2)
        self.assertEqual(goals[0], goals[1])
        self.assertEqual(self.bus.reg['P_Coefficient']['shoulder_lift'], 16)

    def test_ik_keeps_wrists_and_solves_model_translation(self):
        q = np.array([self.q[n] for n in g.NAMES[:-1]])
        target = self.kin.forward_kinematics(q).copy()[:3, 3] + [0, 0, .02]
        answer = solve_translation(self.kin, q, target)
        np.testing.assert_array_equal(answer[3:], q[3:])
        error = np.linalg.norm(self.kin.forward_kinematics(answer).copy()[:3, 3] - target)
        self.assertLess(error, .0002)
        with self.assertRaises((ValueError, g.GuardStop)):
            solve_translation(self.kin, q, [100, 100, 100])

    def test_preview_validates_path_without_any_writes(self):
        session = HardwareSession()
        session.robot, session.bus, session.kin = self.session.robot, self.bus, self.kin
        session.record_feedback(self.bus.feedback())
        state = session.cached_state()
        plan = session.plan_joints({'op': 'move_joints', 'delta_deg': {'shoulder_lift': -4},
                                    'tip_floor_z_m': .08}, state)
        self.assertEqual(plan['delta_deg'], {'shoulder_lift': -4})
        self.assertFalse(self.bus.writes)
        # the positive wrist-roll block is per bench now (control_policy positive_wrist_roll_block_above_deg;
        # labb's arm: -98, partnerlab: none); test it as labb configures it
        import api_runtime
        labb_policy = {**api_runtime.read_policy(), 'positive_wrist_roll_block_above_deg': -98}
        with patch.object(api_runtime, 'read_policy', return_value=labb_policy):
            for step in [{'op': 'move_joints', 'delta_deg': {'wrist_roll': 20}},
                         {'op': 'move_joints', 'delta_deg': {'elbow_flex': 8},
                          'tip_floor_z_m': state['tip_model_m'][2] + .01}]:
                with self.assertRaises(g.GuardStop):
                    session.plan_joints(step, state)
        self.assertFalse(self.bus.writes)

    def test_move_by_accepts_one_pitch_mode(self):
        from api_runtime import validate_step
        self.assertEqual(validate_step({'op': 'move_by', 'dpitch_deg': 15})['dpitch_deg'], 15)
        self.assertEqual(validate_step({'op': 'move_by', 'dz': .01, 'pitch_deg': 40})['pitch_deg'], 40)
        for bad in ({'op': 'move_by', 'keep_pitch': True, 'pitch_deg': 40},
                    {'op': 'move_by', 'pitch_deg': 40, 'dpitch_deg': 5},
                    {'op': 'move_by', 'dpitch_deg': float('nan')}):
            with self.assertRaises(ValueError):
                validate_step(bad)

    def test_pitch_target_sets_tool_pitch_in_place(self):
        q = np.array([15.69, -16.26, 14.42, 70.0, -110.989])
        start = self.kin.forward_kinematics(q).copy()[:3, 3]
        target_pitch = float(sum(q[1:4])) - 15
        answer = solve_translation(self.kin, q, start, pitch_deg=target_pitch)
        self.assertAlmostEqual(float(sum(answer[1:4])), target_pitch, places=6)
        np.testing.assert_allclose(self.kin.forward_kinematics(answer).copy()[:3, 3], start, atol=.0003)

    def test_vertical_ik_keeps_tool_axis_and_detects_wrist_limit(self):
        q = np.array([15.69, -16.26, 14.42, 85.714, -110.989])
        initial = self.kin.forward_kinematics(q).copy()
        pitch = float(sum(q[1:4]))
        target = initial[:3, 3] + [0, 0, .015]
        answer = solve_translation(self.kin, q, target, pitch_deg=pitch)
        actual = self.kin.forward_kinematics(answer).copy()
        np.testing.assert_allclose(actual[:3, 3], target, atol=.0002)
        np.testing.assert_allclose(actual[:3, 2], initial[:3, 2], atol=1e-5)
        self.assertAlmostEqual(sum(answer[1:4]), pitch)
        self.assertEqual(answer[4], q[4])
        self.assertLess(answer[3], 95)
        # A larger lift requires wrist flex beyond the URDF travel; callers
        # must use the existing path validator, not silently drop orientation.
        beyond = solve_translation(self.kin, q, initial[:3, 3] + [0, 0, .035],
                                   pitch_deg=pitch)
        self.assertGreater(beyond[3], 95)
        session = HardwareSession()
        session.robot, session.bus, session.kin = self.session.robot, self.bus, self.kin
        session.record_feedback(self.bus.feedback())
        state = session.cached_state()
        state['position'].update(dict(zip(g.NAMES[:-1], q)))
        state['tip_model_m'] = initial[:3, 3].tolist()
        with self.assertRaises(g.GuardStop):
            session.plan_joints({'op': 'move_joints',
                                 'target_deg': dict(zip(g.NAMES[:-1], beyond)),
                                 'tip_floor_z_m': .06, 'simultaneous': True}, state)
        self.assertFalse(self.bus.writes)

    def test_resume_only_clears_stop_with_enabled_baseline_servos(self):
        import api_runtime
        session = HardwareSession()
        session.robot, session.bus, session.kin = self.session.robot, self.bus, self.kin
        stop = g.ROOT / 'STOP'
        with patch.object(api_runtime, 'read_feedback', side_effect=self.bus.feedback):
            # a disabled servo still refuses, and writes nothing
            stop.write_text('test')
            self.bus.reg['Torque_Enable']['gripper'] = 0
            with self.assertRaises(g.GuardStop):
                session.resume()
            self.assertTrue(stop.exists())
            self.bus.reg['Torque_Enable']['gripper'] = 1
            self.assertFalse(self.bus.writes)
            # gains a move left raised (partnerlab, 2026-11-07) are written back, and resume proceeds
            for register, bad, original in [('P_Coefficient', 32, 16), ('Goal_Velocity', 100, 0),
                                             ('Acceleration', 2, 0)]:
                stop.write_text('test')
                self.bus.reg[register]['gripper'] = bad
                self.assertTrue(session.resume()['resumed'])
                self.assertEqual(self.bus.reg[register]['gripper'], original)
                self.assertFalse(stop.exists())


class CameraFreshnessTests(unittest.TestCase):
    def camera(self):
        camera = Camera.__new__(Camera)  # Never starts VideoCapture.
        camera.condition = threading.Condition()
        camera.frame = np.zeros((2, 2, 3), np.uint8)
        camera.name = 'fake'
        camera.sequence = 10
        camera.received = time.monotonic() - 10
        camera.unix_s = time.time() - 10
        camera.error = None
        return camera

    def test_stale_buffer_is_not_returned_as_current_observation(self):
        camera = self.camera()
        with self.assertRaises(TimeoutError):
            camera.fresh(time.monotonic(), time.monotonic() + .025)

    def test_freshness_waits_for_new_frames_after_request(self):
        camera = self.camera()
        after = time.monotonic()
        def feed():
            for _ in range(3):
                time.sleep(.015)
                with camera.condition:
                    camera.sequence += 1
                    camera.received = time.monotonic()
                    camera.unix_s = time.time()
                    camera.frame += 1
                    camera.condition.notify_all()
        worker = threading.Thread(target=feed)
        worker.start()
        frame, metadata = camera.fresh(after, after + 1)
        worker.join(1)
        self.assertEqual(metadata['sequence'], 13)
        self.assertGreater(metadata['received_monotonic_s'], after)
        self.assertTrue(np.all(frame == 3))

    def test_camera_failure_does_not_reuse_last_good_frame(self):
        camera = self.camera()
        camera.error = 'camera unplugged'
        with self.assertRaisesRegex(RuntimeError, 'unplugged'):
            camera.fresh(time.monotonic(), time.monotonic() + 1)


if __name__ == '__main__':
    unittest.main()
