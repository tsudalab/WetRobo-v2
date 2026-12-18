"""Offline checks for opening-axis convention and upright-turn singularities."""
import unittest
import numpy as np
from scipy.spatial.transform import Rotation
from right_capped_tube import rotation_for_grasp, upright_turn, tip_at_insertion

class PointingPreviewTests(unittest.TestCase):
    def test_preview_and_execution_use_same_destination_and_axis(self):
        from unittest.mock import Mock
        from microtube_transfer import point_payload
        robot = Mock()
        robot.ee.return_value = np.array([.2, .3, .4])
        for destination in (None, [.4, .2, .6]):
            robot.reset_mock()
            config = {'tool_axis': [.3, .65, -.7], 'duration_s': 8.}
            if destination is not None:
                config['flange_m'] = destination
            point_payload(robot, config, True)
            robot.move_path.assert_not_called()
            point_payload(robot, config)
            goal = destination if destination is not None else [.2, .3, .4]
            robot.plan_path.assert_called_once_with([goal], tool_axes=[config['tool_axis']])
            robot.move_path.assert_called_once_with([goal], tool_axes=[config['tool_axis']], duration_s=8.)
            robot.point_tool.assert_not_called()

class ConciseErrorReceiptTests(unittest.TestCase):
    def test_caught_failure_survives_summary_without_completed_step(self):
        from right_capped_tube import execution_summary
        result = dict(phase='move', dry_run=False, steps=[],
            error='Native path rejected: {"solver": "details"}',
            plan={'valid': False, 'motion_commanded': False, 'stages': [{
                'rotation_error_deg': 18.23, 'position_residual_m': .01}]})
        summary = execution_summary(result)
        self.assertEqual(summary['error'], 'Native path rejected')
        self.assertFalse(summary['plan']['valid'])
        self.assertEqual(summary['plan']['stages'][0]['rotation_error_deg'], 18.23)
        self.assertNotIn('motion_commanded', summary)
        self.assertFalse(summary['task_success_verified'])
        # A different failure after dispatch must retain its native receipt.
        result['motion_report'] = {'motion_commanded': True, 'status': 'contact'}
        summary = execution_summary(result)
        self.assertTrue(summary['exception_receipt']['motion_commanded'])
        self.assertEqual(summary['exception_receipt']['status'], 'contact')

    def test_embedded_plan_stays_in_report_not_default_stdout(self):
        import contextlib
        import io
        from right_capped_tube import print_motion_receipt
        error = 'Native path rejected: {"large_plan": "' + 'IK_DETAIL_'*1000 + '"}'
        result = {'phase': 'move', 'error': error, 'execution_summary': {
            'native_receipts': [{'status': 'failed', 'error': error}]}}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            print_motion_receipt(result, '/offline/run')
        self.assertIn('Native path rejected', output.getvalue())
        self.assertIn('/offline/run/report.json', output.getvalue())
        self.assertNotIn('IK_DETAIL_', output.getvalue())
        self.assertEqual(result['error'], error)
        self.assertEqual(result['execution_summary']['native_receipts'][0]['error'], error)

    def test_short_error_is_preserved(self):
        from right_capped_tube import receipt_fields
        self.assertEqual(receipt_fields({'error': 'Lease expired'}, ('error',)),
                         {'error': 'Lease expired'})

class LiftReceiptTests(unittest.TestCase):
    """Pipette regression: jaw rise differs from flange rise; dwell never recloses."""

    def _lift(self, phase='lift', dry_run=False, fail=False, geometry_fail=False):
        import sys, tempfile, types
        from unittest import mock
        import right_capped_tube as unit
        robot=mock.Mock()
        up=np.array([0.,1.,1.])/np.sqrt(2.)
        rotation=Rotation.from_euler('xyz',[.2,-.3,.4]).as_matrix()
        robot.q.return_value=np.zeros(6)
        robot.ee.return_value=np.array([.4,.2,.8])
        robot.down_axis.return_value=-up
        robot._fk_pose.return_value.rotation.return_value.as_matrix.return_value=rotation
        robot.state.return_value=dict(ee_xyz_m=[.4,.2,.8],gripper_ratio=.41)
        robot.plan_path.return_value=dict(valid=True,stages=[])
        robot.move_path.return_value=dict(status='needs_image_review',motion_commanded=True)
        robot.grip.return_value=dict(measured=.41)
        if fail:
            robot.move_path.side_effect=RuntimeError('native interrupted')
        motion=types.ModuleType('hub.motion')
        motion.Arm=lambda *a,**kw:robot
        motion.SITE_IN_LINK6=[0.,0.,0.]
        clearance=types.ModuleType('hub.clearance')
        clearance.jaw_point=mock.Mock(side_effect=[
            {'jaw_point_m':[.5982,-.0575,.8272]},
            {'jaw_point_m':[.5984,-.0550,.8359]}])
        # Deliberately differs from the planned FK rotation: report the hub's
        # measured mounted frame, including its finger direction.
        clearance.link6_pose=mock.Mock(return_value=(rotation.T, np.zeros(3)))
        if geometry_fail:
            clearance.link6_pose.side_effect=RuntimeError('mounted pose unavailable')
        config=dict(hub_root='/unused-offline',arm='other-arm',token='test',
                    lift_m=.035,hold_s=5.)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules,{
            'hub.motion':motion,'hub.clearance':clearance}), \
             mock.patch.object(unit.time,'sleep') as sleep, \
             mock.patch.object(unit.time,'monotonic',side_effect=[20.,25.005]):
            result=unit.run(config,phase,tmp+'/lift',dry_run)
        return robot,rotation,sleep,result

    def test_lift_reports_jaw_rise_and_complete_return_pose_without_reclosing(self):
        import contextlib, io
        from right_capped_tube import print_motion_receipt
        robot,rotation,sleep,result=self._lift()
        self.assertNotIn('error',result)
        robot.grip.assert_not_called()
        robot.move_path.assert_called_once()
        sleep.assert_called_once_with(5.)
        self.assertAlmostEqual(result['hold_elapsed_s'],5.005)
        self.assertAlmostEqual(result['execution_summary']['jaw_rise_m'],.0112/np.sqrt(2.))
        self.assertEqual(result['return_pose']['waypoints_m'],[[.4,.2,.8]])
        np.testing.assert_allclose(result['return_pose']['tool_rotations'][0],rotation)
        output=io.StringIO()
        with contextlib.redirect_stdout(output):
            print_motion_receipt(result,'/offline/lift')
        for field in ('jaw_rise_m','hold_elapsed_s','return_pose','tool_rotations'):
            self.assertIn(field,output.getvalue())
        np.testing.assert_allclose(result['mounted_rotation_robot'], rotation.T)
        np.testing.assert_allclose(result['closing_axis_robot'], rotation.T[:, 1])
        self.assertIn('closing_axis_robot', output.getvalue())
        self.assertFalse(result['execution_summary']['task_success_verified'])

    def test_mounted_read_failure_keeps_native_failure_and_state_without_retry(self):
        robot,_,sleep,result=self._lift(fail=True,geometry_fail=True)
        self.assertEqual(result['error'],'native interrupted')
        self.assertEqual(result['mounted_geometry_error'],'mounted pose unavailable')
        self.assertIn('after',result)
        self.assertIn('jaw_point_m',result['geometry'])
        robot.move_path.assert_called_once()
        robot.grip.assert_not_called()
        sleep.assert_not_called()

    def test_geometry_alias_reads_the_same_frame_without_actuation(self):
        robot,rotation,sleep,result=self._lift(phase='geometry')
        self.assertFalse(result['hardware_motion'])
        np.testing.assert_allclose(result['closing_axis_robot'],rotation.T[:,1])
        robot.move_path.assert_not_called()
        robot.grip.assert_not_called()
        sleep.assert_not_called()

    def test_close_lift_closes_once_before_motion_not_again_for_dwell(self):
        robot,_,sleep,result=self._lift('close_lift')
        self.assertNotIn('error',result)
        robot.grip.assert_called_once()
        sleep.assert_called_once_with(5.)

    def test_dry_run_or_interrupted_move_never_dwells_or_retries(self):
        for dry,fail in ((True,False),(False,True)):
            with self.subTest(dry=dry,fail=fail):
                robot,_,sleep,result=self._lift(dry_run=dry,fail=fail)
                robot.grip.assert_not_called()
                sleep.assert_not_called()
                self.assertEqual(robot.move_path.call_count,0 if dry else 1)
                self.assertIn('return_pose',result)
                if fail:
                    self.assertEqual(result['error'],'native interrupted')


class ApproachDefaultsTests(unittest.TestCase):
    """Reviewed orientation is not silently replaced by a cheaper wrist branch."""

    def _preview(self, changes):
        import sys
        import tempfile
        import types
        from unittest import mock
        import right_capped_tube as unit
        robot = mock.Mock()
        robot.q.return_value = np.zeros(6)
        robot.state.return_value = {'q_rad': [0.]*6}
        robot.down_axis.return_value = np.array([0., 0., -1.])
        robot._fk_pose.return_value.rotation.return_value.as_matrix.return_value = np.eye(3)
        robot.profile = {'tool': {'mount_rotation_deg': 17.,
                                  'jaw_point_link6_m': [0., 0., .121]}}
        plans = [dict(valid=True, start_q_rad=[0.]*6,
                      stages=[dict(q=[travel]*6, rotation_error_deg=0.)])
                 for travel in (.8, .2)]
        robot.plan_path.side_effect = plans
        motion = types.ModuleType('hub.motion')
        motion.Arm = mock.Mock(return_value=robot)
        motion.SITE_IN_LINK6 = [0., 0., 0.]
        clearance = types.ModuleType('hub.clearance')
        clearance.jaw_point = lambda arm: {'jaw_point_m': [0., 0., 0.]}
        config = dict(hub_root='/unused-offline', arm='test-arm', token='test',
                      cap_m=[.3, .1, .4], body_direction=[1., 0., 0.],
                      hover_m=0., open_ratio=.9, **changes)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {
            'hub.motion': motion, 'hub.clearance': clearance
        }):
            result = unit.run(config, 'approach', tmp+'/preview', True)
        self.assertNotIn('error', result)
        robot.move_path.assert_not_called()
        robot.grip.assert_not_called()
        return robot, result

    def test_explicit_roll_including_zero_preserves_selected_direction(self):
        for roll in (0., 55.):
            with self.subTest(roll=roll):
                robot, result = self._preview({'grasp_tool_roll_deg': roll})
                robot.plan_path.assert_called_once()
                self.assertNotIn('half_turn', result)
                self.assertEqual(len(robot.plan_path.call_args.args[0]), 1)

    def test_half_turn_search_remains_available_without_replanning_winner(self):
        for changes in ({}, {'grasp_tool_roll_deg': 55., 'grasp_half_turn': 'auto'}):
            with self.subTest(changes=changes):
                robot, result = self._preview(changes)
                self.assertEqual(robot.plan_path.call_count, 2)
                self.assertEqual(result['half_turn']['chosen'], 'turned')
                self.assertEqual(result['plan']['stages'][0]['q'], [.2]*6)


class InsertionYawPreviewTests(unittest.TestCase):
    """Prefer insertion accuracy over a merely valid free-space posture; no motion."""

    def test_default_search_ranks_goal_orientation_and_preserves_measured_target(self):
        import tempfile
        from unittest import mock
        import right_capped_tube as unit
        config = dict(tip_target_m=[.2, .3, .4], observed_cap_m=[.1, .2, .3],
                      observed_tip_m=[.1, .2, .2], body_direction=[0., 0., -.1])

        def plan(trial, phase, output, dry_run):
            output.mkdir()
            self.assertEqual(phase, 'right')
            self.assertTrue(dry_run)
            self.assertEqual(trial['tip_target_m'], config['tip_target_m'])
            yaw = trial['upright_yaw_deg']
            # Like the real run: several plans are valid but miss orientation.
            return dict(plan=dict(valid=yaw != 0, stages=[dict(
                rotation_error_deg=0. if yaw in (0, -60) else 8.,
                position_residual_m=0. if yaw == 0 else .001,
                q=[0.]*6)]))

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(unit, 'run', side_effect=plan) as run:
            rows = unit.preview_yaws(config, tmp+'/preview')
        self.assertEqual(rows[0]['yaw_deg'], -60)
        self.assertEqual(rows[-1]['yaw_deg'], 0)  # invalid despite zero endpoint errors
        self.assertEqual(run.call_count, 6)
        self.assertNotIn('upright_yaw_deg', config)

    def test_explicit_candidate_set_is_not_expanded(self):
        import tempfile
        from unittest import mock
        import right_capped_tube as unit

        def plan(trial, phase, output, dry_run):
            output.mkdir()
            return dict(plan=dict(valid=True, stages=[dict(
                rotation_error_deg=0., position_residual_m=0., q=[0.]*6)]))

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(unit, 'run', side_effect=plan):
            rows = unit.preview_yaws({'yaw_candidates_deg': [17.]}, tmp+'/preview')
        self.assertEqual([r['yaw_deg'] for r in rows], [17.])


class GeometryTests(unittest.TestCase):
    def test_unmounted_reference_is_link6_x(self):
        down=np.array([0.,-1.,-1.])/np.sqrt(2)
        closing=np.array([1.,0.,0.])
        mount=[0.,-1.57,0.]
        site=rotation_for_grasp(down,closing,mount,reference='unmounted_x')
        link6=site@Rotation.from_euler('xyz',mount).as_matrix().T
        np.testing.assert_allclose(link6[:,0],closing,atol=1e-12)
        np.testing.assert_allclose(link6[:,2],down,atol=1e-12)

    def test_default_matches_physical_finger_travel_for_different_mounts(self):
        down=np.array([.2,-.7,-.9]);down/=np.linalg.norm(down)
        closing=np.cross(down,[0.,0.,1.]);closing/=np.linalg.norm(closing)
        site_rpy=[.1,-1.2,.3]
        for mount_deg in (-74.5,0.,42.104,91.):
            site=rotation_for_grasp(down,closing,site_rpy,mount_deg)
            physical=site@Rotation.from_euler('xyz',site_rpy).as_matrix().T
            physical=physical@Rotation.from_euler('z',mount_deg,degrees=True).as_matrix()
            # The hub tool mesh translates finger origins along mounted y.
            finger_a=physical@np.array([0.,-.025,.1358])
            finger_b=physical@np.array([0., .025,.1358])
            np.testing.assert_allclose((finger_b-finger_a)/.05,closing,atol=1e-12)
            np.testing.assert_allclose(physical[:,2],down,atol=1e-12)
            self.assertAlmostEqual(np.linalg.det(site),1.)

    def test_turn_preserves_length_and_rights_body_for_any_yaw(self):
        up=np.array([0.,1.,1.])/np.sqrt(2)
        for body in ([.03,.01,-.1],up,-up):
            for yaw in (-150,0,90):
                turn=upright_turn(body,up,yaw)
                np.testing.assert_allclose(turn@body,-up*np.linalg.norm(body),atol=1e-12)
                np.testing.assert_allclose(turn@turn.T,np.eye(3),atol=1e-12)
                self.assertAlmostEqual(np.linalg.det(turn),1.)

    def test_observed_tip_offset_rotates_about_current_jaw(self):
        jaw=np.array([.2,.3,.4]);tip=np.array([.25,.28,.31])
        goal=np.array([.4,.2,.3]);turn=upright_turn(tip-jaw,[0,1,1],30)
        destination=goal-turn@(tip-jaw)
        np.testing.assert_allclose(destination+turn@(tip-jaw),goal,atol=1e-12)

    def test_tilted_insertion_axis_crosses_hole_center(self):
        up=np.array([0.,1.,1.])/np.sqrt(2);hole=np.array([.4,.2,.3])
        body=-up*np.cos(np.pi/6)+np.array([-1.,0.,0.])*np.sin(np.pi/6)
        tip=tip_at_insertion(hole,up,body,.025)
        self.assertAlmostEqual(float((hole-tip)@up),.025)
        crossing=tip-body*((tip-hole)@up)/(body@up)
        np.testing.assert_allclose(crossing,hole,atol=1e-12)

class InsertionCheckTests(unittest.TestCase):
    """check_insertion: the tube's measured top and body against the hole, nothing moved (2026-12-02)."""

    def _run(self, top, body, tip=None, length_mm=115):
        import tempfile
        from pathlib import Path
        from unittest import mock
        import right_capped_tube as unit
        root = next((p for p in Path(unit.__file__).resolve().parents if (p / 'hub' / 'vision.py').is_file()), None)
        if root is None or not (root / 'api' / 'see' / 'rack-holes' / 'rack_holes.py').is_file():
            self.skipTest('needs the hub checkout this workspace belongs to')
        hub_root = str(root)
        up = (np.array([0., 1., 1.]) / np.sqrt(2)).tolist()
        config = dict(hub_root=hub_root, arm='arm4', length_mm=length_mm, object_dia_mm=29,
                      hole=dict(centre_m=[0.4, -0.2, 0.83], up=up, dia_mm=30.0, deck_height_mm=55.0),
                      points=dict(held_top={'front': [.5, .5]}, held_body={'front': [.5, .6]}))
        fake = {'held_top': {'point_robot_m': top, 'ray_distance_m': 0.001},
                'held_body': {'point_robot_m': body, 'ray_distance_m': 0.001}}
        if tip is not None:
            # tip-in-cameras uses point_m; an obscured body need not be selected.
            fake['held_tip'] = {'point_m': tip, 'ray_distance_m': 0.001}
        if body is None:
            del fake['held_body']
        with mock.patch.object(unit, 'measure', return_value=fake), tempfile.TemporaryDirectory() as tmp:
            return unit.check_insertion(config, Path(tmp))['insertion']

    def test_seated_tube_reads_in_and_a_rim_rest_reads_outside(self):
        up = np.array([0., 1., 1.]) / np.sqrt(2)
        centre = np.array([0.4, -0.2, 0.83])
        bottom = centre - up * 0.050                       # 50 mm down the hole
        seated = self._run((bottom + up * 0.115).tolist(), (bottom + up * 0.075).tolist())
        self.assertEqual(seated['verdict'], 'in')
        side = np.array([1., 0., 0.])
        tilt = np.cos(np.radians(15)) * up + np.sin(np.radians(15)) * side
        rim = centre + side * 0.017                        # resting on the far rim, tilted
        bottom = rim - tilt * 0.006 / (tilt @ up)
        resting = self._run((bottom + tilt * 0.115).tolist(), (bottom + tilt * 0.075).tolist())
        self.assertEqual(resting['verdict'], 'outside')

    def test_visible_tip_replaces_wrong_nominal_length_and_body_direction(self):
        up = np.array([0., 1., 1.]) / np.sqrt(2)
        centre = np.array([0.4, -0.2, 0.83])
        tip = centre - up * .050
        top = tip + up * .128
        misleading_body = top + np.array([.05, 0., 0.])
        for body in (misleading_body.tolist(), None):
            result = self._run(top.tolist(), body, tip.tolist(), length_mm=80)
            self.assertEqual(result['verdict'], 'in')

    def test_visible_tip_on_rim_is_not_hidden_by_long_nominal_length(self):
        up = np.array([0., 1., 1.]) / np.sqrt(2)
        centre = np.array([0.4, -0.2, 0.83])
        tip = centre + np.array([.025, 0., 0.])
        result = self._run((tip+up*.128).tolist(), None, tip.tolist(), length_mm=180)
        self.assertEqual(result['verdict'], 'outside')


class ClosurePhaseTests(unittest.TestCase):
    """An empty close must be observable without the old automatic lift."""

    def _run_close(self, dry_run=False):
        import sys
        import tempfile
        import types
        from unittest import mock
        import right_capped_tube as unit
        robot = mock.Mock()
        robot.down_axis.return_value = np.array([0., -1., 0.])
        robot.state.return_value = {'gripper_ratio': 0.001}
        robot.gripper.return_value = 0.001
        robot.pressing.return_value = mock.MagicMock()
        robot.grip.return_value = {'measured': 0.001, 'jaw_width_mm': 0.1}
        motion = types.ModuleType('hub.motion')
        motion.Arm = mock.Mock(return_value=robot)
        motion.SITE_IN_LINK6 = [0., 0., 0.]
        clearance = types.ModuleType('hub.clearance')
        clearance.jaw_point = lambda arm: {'jaw_point_m': [0., 0., 0.]}
        config = dict(hub_root='/unused-offline', arm='test-arm', token='test-token')
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {
            'hub.motion': motion, 'hub.clearance': clearance
        }):
            result = unit.run(config, 'close', tmp+'/close', dry_run)
        return robot, result

    def test_empty_close_returns_actual_aperture_without_planning_or_lifting(self):
        robot, result = self._run_close()
        self.assertNotIn('error', result)
        robot.grip.assert_called_once_with(0., duration_s=None)
        robot.pressing.assert_called_once_with()
        robot.plan_path.assert_not_called()
        robot.move_path.assert_not_called()
        self.assertEqual(result['steps'][0]['grip']['measured'], 0.001)
        self.assertIn('in-place', result['next_review'])

    def test_dry_close_dispatches_no_actuator_command(self):
        robot, result = self._run_close(dry_run=True)
        self.assertNotIn('error', result)
        robot.grip.assert_not_called()
        robot.move_path.assert_not_called()


class CorrectionAndReceiptTests(unittest.TestCase):
    def test_rack_api_diameter_spelling_and_existing_precedence(self):
        from unittest import mock
        import right_capped_tube as unit
        racks = mock.Mock()
        receipt = {'free': [], 'occupied': [], 'pictures': ['clipped.png']}
        racks.free_holes.return_value = receipt
        config = dict(hub_root='/unused-offline', arm='test-arm', diameter_mm=29.5, cameras=['front'])
        with mock.patch.object(unit, 'rack_holes', return_value=racks):
            self.assertIs(unit.free_holes(config, None), receipt)
            self.assertEqual(racks.free_holes.call_args.args[0], 29.5)
            self.assertIs(unit.free_holes(dict(config, object_dia_mm=31), None), receipt)
            self.assertEqual(racks.free_holes.call_args.args[0], 31)

    def test_reviewed_rack_region_retains_free_hole_filtering_and_receipt(self):
        from unittest import mock
        import right_capped_tube as unit
        racks=mock.Mock()
        recorded={'colour':'blue','deck_height_mm':54.8}
        racks.facts.return_value=recorded
        receipt={'free':[{'id':'large-free'}], 'too_small':[{'id':'small'}],
                 'occupied':[{'id':'large-occupied'}], 'pictures':['review.png']}
        racks.free_holes.return_value=receipt
        regions={'task-camera':[.2,.3,.4,.5]}
        config=dict(hub_root='/unused-offline',arm='test-arm',object_dia_mm=29.5,
                    cameras=['task-camera'],rack_image_regions=regions)
        with mock.patch.object(unit,'rack_holes',return_value=racks):
            result=unit.free_holes(config,None)
        self.assertIs(result,receipt)
        self.assertEqual(racks.free_holes.call_args.kwargs['rack_facts']['image_regions'],regions)
        self.assertNotIn('image_regions',recorded)
        racks.merge.assert_not_called()

    def _correction(self, dry_run):
        import sys
        import tempfile
        import types
        from unittest import mock
        import right_capped_tube as unit
        robot=mock.Mock()
        q=np.array([.5,2.4,-1.5,.5,-.9,.1])
        rotation=Rotation.from_euler('xyz',[.7,-.2,.9]).as_matrix()
        robot.q.return_value=q
        robot._fk_pose.return_value.rotation.return_value.as_matrix.return_value=rotation
        robot.down_axis.return_value=np.array([0.,-1.,0.])
        robot.state.return_value={'q_rad':q.tolist()}
        robot.plan_path.return_value={'stages':[{'q':q.tolist()}], 'valid':True}
        robot.move_path.return_value={'status':'contact','motion_commanded':True}
        motion=types.ModuleType('hub.motion')
        motion.Arm=mock.Mock(return_value=robot);motion.SITE_IN_LINK6=[0.,0.,0.]
        clearance=types.ModuleType('hub.clearance')
        clearance.jaw_point=lambda arm: {'jaw_point_m':[.1,.2,.3]}
        config=dict(hub_root='/unused-offline',arm='test-arm',token='test-token',
                    goal_m=[.45,.08,.57],tool_axes=[[0.,0.,-1.]])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules, {
            'hub.motion':motion,'hub.clearance':clearance
        }):
            result=unit.run(config,'correct',tmp+'/correct',dry_run)
        return robot,rotation,result

    def test_correction_plans_and_executes_measured_full_rotation(self):
        robot,rotation,result=self._correction(False)
        self.assertNotIn('error',result)
        for call in (robot.plan_path.call_args,robot.move_path.call_args):
            np.testing.assert_allclose(call.kwargs['tool_rotations'][0],rotation)
            self.assertNotIn('tool_axes',call.kwargs)
        robot.move_to.assert_not_called()
        self.assertEqual(result['execution_summary']['native_receipts'][0]['status'],'contact')

    def test_dry_correction_plans_without_actuation(self):
        robot,_,result=self._correction(True)
        self.assertNotIn('error',result)
        robot.plan_path.assert_called_once()
        robot.move_path.assert_not_called()
        robot.move_to.assert_not_called()

    def test_native_failure_and_wrist_shortfall_are_not_hidden_by_valid_plan(self):
        from right_capped_tube import execution_summary
        result=dict(before={'q_rad':[0,0,0,0,0,1.34]},
                    after={'q_rad':[0,0,0,0,0,1.34]},
                    plan={'valid':True,'stages':[{'q':[0,0,0,0,0,2.56]}]},
                    steps=[{'status':'contact','motion_commanded':True}])
        summary=execution_summary(result)
        self.assertAlmostEqual(summary['final_joint_error_rad'][5],1.22)
        self.assertEqual(summary['measured_joint_change_rad'][5],0.)
        self.assertEqual(summary['native_receipts'][0]['status'],'contact')
        self.assertFalse(summary['task_success_verified'])
        park=execution_summary({'steps':[{'reached':False,'worst_joint_error_rad':.0545}]})
        self.assertIs(park['native_receipts'][0]['reached'],False)
        self.assertEqual(park['native_receipts'][0]['worst_joint_error_rad'],.0545)


if __name__=='__main__': unittest.main()


class SeatTests(unittest.TestCase):
    """seat: insert, check, let go only when in; otherwise re-aim and try again (2026-12-03)."""

    class Pose:
        def __init__(self, p, R):
            self.p, self.R = np.asarray(p, float), np.asarray(R, float)
        def translation(self):
            return self.p
        def rotation(self):
            R = self.R
            return type('Rot', (), {'as_matrix': lambda _self: R})()

    def _run(self, verdicts, dry_run=False):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from PIL import Image
        import right_capped_tube as unit
        robot = mock.Mock()
        robot.q.return_value = np.zeros(6)
        robot._fk_pose.return_value = self.Pose([0.4, -0.2, 1.0], np.eye(3))
        robot.move_path.return_value = {'status': 'needs_image_review'}
        robot.plan_path.return_value = {'valid': True}
        robot.grip.return_value = {'measured': 0.6}
        up = np.array([0., 0., 1.])
        racks = mock.Mock()
        racks.facts.return_value = {'deck_height_mm': 55.0}
        checks = iter([{'insertion': {'verdict': v, 'offset_at_deck_m': off}} for v, off in verdicts])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            def fake_measure(hub_root, arm, points, output):
                (output/'held_top').mkdir(parents=True)
                Image.new('RGB', (64, 48)).save(output/'held_top'/'front-raw.png')
                Image.new('RGB', (64, 48)).save(output/'held_top'/'side-raw.png')
                return {'held_top': {'point_robot_m': [0.4, -0.2, 0.95], 'views': [
                            {'camera': 'front', 'pixel': [30, 20]}, {'camera': 'side', 'pixel': [31, 22]}]},
                        'held_body': {'point_robot_m': [0.4, -0.2, 0.90]}}
            config = dict(hub_root='/unused', arm='arm1', length_mm=115, object_dia_mm=29, seat_mode='tracked',
                          hole={'centre_m': [0.45, -0.2, 0.83], 'dia_mm': 30.0}, points={})
            with mock.patch.object(unit, 'rack_holes', return_value=racks), \
                 mock.patch.object(unit, 'measure', side_effect=fake_measure), \
                 mock.patch.object(unit, '_seat_check', side_effect=lambda *a: next(checks)):
                result = unit.seat(robot, config, out, up, dry_run)
        return robot, result

    def test_lets_go_only_after_the_check_says_in(self):
        robot, result = self._run([('outside', [0.004, 0., 0.]), ('in', [0., 0., 0.])])
        self.assertEqual(result['status'], 'seated')
        robot.grip.assert_called_once()
        self.assertEqual(len(result['rounds']), 2)
        self.assertEqual(result['rounds'][1]['aim_mm'], [-4.0, 0.0, 0.0])      # re-aimed by the offset
        self.assertEqual(robot.move_path.call_count, 3)                        # two rounds and the retreat
        second = robot.move_path.call_args_list[1].args[0]
        self.assertAlmostEqual(second[0][2] - 1.0, 0.03)                       # rises before re-aiming

    def test_never_opens_when_every_round_misses(self):
        robot, result = self._run([('outside', [0.01, 0., 0.])] * 3)
        self.assertEqual(result['status'], 'not_seated')
        robot.grip.assert_not_called()
        self.assertIn('lift_out', result)

    def test_dry_run_plans_the_first_round_and_moves_nothing(self):
        robot, result = self._run([], dry_run=True)
        self.assertEqual(result['status'], 'planned')
        robot.move_path.assert_not_called(); robot.grip.assert_not_called()
        last = result['rounds'][0]['waypoints_m'][-1]
        # bottom 115 mm below the top (0.95) -> 0.835; moved to the hole centre, 52 mm below the deck
        self.assertAlmostEqual(last[0], 0.45, places=4)
        self.assertAlmostEqual(last[2], 1.0 + (0.83 - 0.052) - 0.835, places=4)


class DetailCompositionTests(unittest.TestCase):
    def test_dry_run_and_failed_phase_receipt_survive_detail_composition(self):
        import json, tempfile, types
        from pathlib import Path
        from unittest import mock
        import right_capped_tube as unit
        renderer = types.ModuleType('show_object_depth')
        renderer.render_depth_detail = mock.Mock(return_value={'image': 'detail.png'})
        renderer.render_rgb_detail = mock.Mock(return_value={'image': 'rgb.png'})
        failed = {'error': 'native planner refusal', 'dry_run': True}
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.dict('sys.modules', {'show_object_depth': renderer}), \
             mock.patch.object(unit, 'run', return_value=failed) as phase:
            out = Path(tmp)/'review'
            config = {'detail_views': [{'observation': 'saved-observation'}]}
            self.assertEqual(unit.detailed_phase(config, 'move', out, True), failed)
            phase.assert_called_once_with(config, 'move', out/'phase', True)
            report = json.loads((out/'report.json').read_text())
            self.assertEqual(report['phase_result'], failed)
            self.assertEqual(report['details'], [{'image': 'rgb.png'}])
            renderer.render_depth_detail.assert_not_called()
            unit.detailed_phase({'detail_views': [{'observation': 'saved-observation', 'mode': 'depth'}]},
                                'move', Path(tmp)/'depth', True)
            renderer.render_depth_detail.assert_called_once_with(
                observation='saved-observation', output=Path(tmp)/'depth/detail0')


class PlaneProvenanceTests(unittest.TestCase):
    def test_assumed_height_is_not_reported_as_measured(self):
        import tempfile, types
        from pathlib import Path
        from unittest import mock
        import right_capped_tube as unit
        vision = types.ModuleType('hub.vision')
        frame = types.SimpleNamespace(rgb=np.zeros((20,20,3), dtype=np.uint8),
                                      fx=10, fy=10, cx=10, cy=10)
        vision.snapshot = mock.Mock(return_value=frame)
        vision.to_robot = lambda camera, points, **kw: np.asarray(points)
        vision.ray_to_plane = mock.Mock(return_value=np.array([0.,0.,1.]))
        hub = types.ModuleType('hub'); hub.vision = vision
        config = dict(arm='test', source_camera='a', target_camera='b',
                      source_pixel=[.5,.5], plane_normal=[0,0,2], plane_point_m=[0,0,1])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict('sys.modules', {'hub': hub, 'hub.vision': vision}):
            result = unit.plane_correspondence(config, Path(tmp))
            self.assertTrue(result['plane']['provenance'].startswith('hypothesis:'))
            self.assertFalse(result['landmark_identity_verified'])
            self.assertEqual(result['plane']['point_robot_m'], [0.,0.,1.])
            result = unit.plane_correspondence({**config, 'plane_provenance': 'measured: support/report.json'}, Path(tmp))
            self.assertEqual(result['plane']['provenance'], 'measured: support/report.json')


class RackMeasurementTests(unittest.TestCase):
    def test_named_rack_uses_deck_instead_of_table_depth_without_arm_client(self):
        import json, tempfile, types
        from pathlib import Path
        from unittest import mock
        import right_capped_tube as unit
        vision = types.ModuleType('hub.vision')
        frame = types.SimpleNamespace(rgb=np.zeros((21,21,3), dtype=np.uint8),
                                      fx=10., fy=10., cx=10., cy=10., unix_s=123.)
        vision.snapshot = mock.Mock(return_value=frame)
        vision.to_robot = lambda camera, points, **kw: np.asarray(points)
        vision.point_at = mock.Mock(return_value={'point_m':[0.,0.,2.]})
        def ray(frame, plane, u, v):
            direction = np.array([(u-frame.cx)/frame.fx, (v-frame.cy)/frame.fy, 1.])
            return direction * (-plane['offset_m'] / (direction @ plane['normal']))
        vision.ray_to_plane = ray
        hub = types.ModuleType('hub'); hub.vision = vision
        racks = types.SimpleNamespace(
            facts=mock.Mock(return_value={'deck_height_mm':200.}),
            arm_table=mock.Mock(return_value=(np.array([0.,0.,1.]),1.)))
        config = dict(hub_root='/unused', arm='different-arm', rack='other-rack',
                      depth_points={'camera':{'rim':[.5,.5]}})
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.dict('sys.modules', {'hub':hub, 'hub.vision':vision}), \
             mock.patch.object(unit, 'rack_holes', return_value=racks):
            row = unit.run(config, 'measure_depth', str(Path(tmp)/'rack'))['rim']
            np.testing.assert_allclose(row['point_robot_m'], [0.,0.,1.2])
            self.assertEqual(row['readings'][0]['point_robot_m'], [0.,0.,2.])
            self.assertFalse(row['landmark_identity_verified'])
            self.assertEqual(json.loads(Path(row['target_report']).read_text())['point_robot_m'], row['point_robot_m'])
            vision.snapshot.assert_called_once_with('camera')
            racks.facts.assert_called_once_with('other-rack')
            racks.arm_table.assert_called_once_with('different-arm')
            # The existing projection phase also reads that plane without caller-supplied coordinates.
            projected = unit.plane_correspondence(dict(config, source_camera='camera',
                target_camera='other', source_pixel=[.5,.5]), Path(tmp))
            np.testing.assert_allclose(projected['point_robot_m'], [0.,0.,1.2])
            self.assertIn('other-rack', projected['plane']['provenance'])
            raw = unit.run({k:v for k,v in config.items() if k!='rack'},
                           'measure_depth', str(Path(tmp)/'opaque'))['rim']
            self.assertNotIn('measurement_method', raw)
            self.assertEqual(raw['readings'][0]['point_robot_m'], [0.,0.,2.])


class ReviewedSeatTests(unittest.TestCase):
    def _seat(self, dry_run):
        import tempfile
        from pathlib import Path
        from unittest import mock
        import right_capped_tube as unit
        robot=mock.Mock()
        robot.ee.return_value=np.array([.4,.2,.8])
        rotation=Rotation.from_euler('xyz',[.2,.3,.4]).as_matrix()
        robot._fk_pose.return_value=SeatTests.Pose(robot.ee.return_value,rotation)
        robot.plan_path.return_value={'valid':True}
        robot.move_path.return_value={'status':'needs_image_review'}
        config=dict(hub_root='/unused',arm='other-arm',hole={'centre_m':[.5,.3,.6]},
                    points={'held_tip':{'a':[.2,.3],'b':[.4,.5]}},
                    tip_length_mm=999,entry_clearance_m=.02,insertion_m=.01)
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(unit,'measure',return_value={'held_tip':{'point_robot_m':[.45,.25,.65]}}) as measure, \
             mock.patch.object(unit,'_seat_check') as tracker:
            result=unit.seat(robot,config,Path(tmp),np.array([0.,0.,1.]),dry_run)
            measure.assert_called_once()
            tracker.assert_not_called()
        return robot,rotation,result

    def test_default_uses_visible_tip_despite_old_length_and_keeps_measured_rotation(self):
        robot,rotation,result=self._seat(False)
        np.testing.assert_allclose(result['waypoints_m'],[[.45,.25,.77],[.45,.25,.74]])
        for R in robot.move_path.call_args.kwargs['tool_rotations']:
            np.testing.assert_allclose(R,rotation)
        robot.grip.assert_not_called()
        robot.move_path.assert_called_once()
        self.assertEqual(result['status'],'insertion_attempted')
        self.assertNotIn('inferred_tip_m',result)

    def test_default_dry_run_only_measures_and_plans(self):
        robot,_,result=self._seat(True)
        robot.move_path.assert_not_called()
        robot.grip.assert_not_called()
        self.assertEqual(result['status'],'planned')

    def test_failed_retreat_retains_open_grip_and_after_state(self):
        import sys, tempfile, types
        from unittest import mock
        import right_capped_tube as unit
        robot=mock.Mock()
        robot.q.return_value=np.zeros(6)
        robot.ee.return_value=np.array([.4,.2,.8])
        robot._fk_pose.return_value=SeatTests.Pose(robot.ee.return_value,np.eye(3))
        robot.down_axis.return_value=np.array([0.,0.,-1.])
        robot.state.side_effect=[{'gripper_ratio':.12},{'gripper_ratio':.24}]
        robot.plan_path.return_value={'valid':False,'stages':[]}
        robot.grip.return_value={'measured':.24}
        robot.move_path.side_effect=RuntimeError('native IK unreachable')
        motion=types.ModuleType('hub.motion')
        motion.Arm=lambda *a,**kw:robot
        motion.SITE_IN_LINK6=[0.,0.,0.]
        clearance=types.ModuleType('hub.clearance')
        clearance.jaw_point=lambda arm:{'jaw_point_m':[.4,.2,.8]}
        config=dict(hub_root='/unused',arm='other-arm',token='test',open_ratio=.25,retreat_m=.08)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(sys.modules,{
            'hub.motion':motion,'hub.clearance':clearance}):
            result=unit.run(config,'release',tmp+'/release')
        self.assertEqual(result['after']['gripper_ratio'],.24)
        self.assertEqual(result['steps'][0]['grip']['measured'],.24)
        self.assertEqual(result['error'],'native IK unreachable')


class HalfTurnTests(unittest.TestCase):
    """approach: the same grasp half a turn round, when the arm reaches that one with less travel (2026-12-03)."""

    def test_cost_prefers_reached_then_less_travel_and_rotation(self):
        from right_capped_tube import _plan_cost
        start = [0., 0., 0., 0., 0., 0.]
        near = {'valid': True, 'start_q_rad': start, 'stages': [{'q': [0.1, 0, 0, 0, 0, 0.2]}]}
        far = {'valid': True, 'start_q_rad': start, 'stages': [{'q': [0.1, 0, 0, 0, 0, 2.5]}]}
        off = {'valid': True, 'start_q_rad': start, 'stages': [{'q': [0.1, 0, 0, 0, 0, 0.2], 'rotation_error_deg': 30.}]}
        unreached = {'valid': False, 'start_q_rad': start, 'stages': [{'q': start}]}
        self.assertLess(_plan_cost(near), _plan_cost(far))
        self.assertLess(_plan_cost(near), _plan_cost(off))
        self.assertLess(_plan_cost(far), _plan_cost(unreached))
