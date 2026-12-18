"""Offline sequence/stop tests; no imports connect to an arm."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
import threaded_cap as api
from test_cap_loop import FakeBackend, actual


class Tests(unittest.TestCase):
    def test_readiness_exposes_optional_timed_grip_dependency(self):
        import json
        from hub import readiness
        field='torque_headroom.rise_above_hold_Nm_p99'
        for unit in ('cap/two-arm-threaded-cap','cap/supported-cap-loop'):
            with self.subTest(unit=unit):
                need=json.loads((api.ROOT/unit/'needs.json').read_text())
                profile={'gripper':{'max_opening_m':.1},
                         'torque_model':{'firm_rise_Nm':[.4]*6},
                         'limits':{'torque_Nm':[3.]*6,'tool_roll_joint_rad':[-2.,2.]}}
                with patch.object(readiness,'_calibrated',return_value=['front','side']):
                    missing=readiness.missing_for(need,'test_arm',profile)
                    self.assertEqual(len(missing),1)
                    self.assertIn(field,missing[0]['missing'])
                    self.assertIn('Ordinary grip',missing[0]['why'])
                    profile['torque_headroom']={'rise_above_hold_Nm_p99':[.2]*6}
                    self.assertEqual(readiness.missing_for(need,'test_arm',profile),[])

    def test_malformed_correction_is_reviewed_without_dispatch_or_cleanup(self):
        t=self.task();reviews=[]
        t.backends['turner'].phase=lambda *a:self.fail('Malformed action dispatched')
        t.cleanup=lambda:self.fail('Preparation error triggered cleanup')
        def recover(label,row):
            reviews.append((label,row['error']))
            return {'continue_after_correction':True,'evidence':'Corrected action reviewed'}
        t.review=recover
        result=t.step('turner',{'name':'move','up_m':.03})
        self.assertEqual(reviews,[('correction exception',"'kind'")])
        self.assertEqual(result['verdict'],'exception')
        self.assertIn('end_s',result)
        self.assertTrue(result['recovered_by_review']['continue_after_correction'])

    def test_preparation_error_without_recovery_still_propagates(self):
        t=self.task();t.review=lambda *a:{}
        t.backends['turner'].phase=lambda *a:self.fail('Malformed action dispatched')
        with self.assertRaises(KeyError):t.step('turner',{'name':'move'})
        self.assertEqual(t.steps[-1]['error'],"'kind'")

    def test_corrected_review_uses_current_receipt_without_nested_history(self):
        t=self.task();t.capture=lambda label:{'wrist_views':{'arm3':'hand.png'}}
        requests=[]
        answers=iter([{'corrections':[{'role':'turner','action':{'kind':'move','up_m':.03}}]},
                      {'evidence':'Current pose reviewed'}])
        def bridge(kind,**payload):
            requests.append(payload);return next(answers)
        t.bridge=bridge
        t.step=lambda *a:{'measured':'new receipt'}
        t.review('align',{'old':'large previous receipt'})
        self.assertEqual(requests[0]['result'],{'old':'large previous receipt'})
        self.assertEqual(requests[1]['result'],{'receipt':{'measured':'new receipt'},'remaining_suggestions':[]})
        self.assertIn('pictures.wrist_views',requests[0]['instruction'])
        self.assertIn('wrist_review',requests[0]['instruction'])

    def test_review_carries_wrist_twist_and_cable_first_guidance(self):
        t=self.task();t.capture=lambda label:{}
        q=iter([[0,0,0,0.,0,0.5],[0,0,0,0.,0,0.5],[0,0,0,0.1,0,0.5+np.pi],[0,0,0,0.,0,0.5]])
        backend=SimpleNamespace(arm=t.backends['turner'].arm,
                                phase=lambda *a:{'state':{'q_rad':next(q)}})
        t.backends={'turner':backend,'holder':backend}
        requests=[]
        t.bridge=lambda kind,**p:requests.append(p) or {}
        t.review('first');t.review('after turn')
        self.assertEqual(requests[0]['wrist_twist_since_start']['turner'],{'j4_deg':0.,'j6_deg':0.})
        self.assertEqual(requests[1]['wrist_twist_since_start']['turner'],{'j4_deg':5.7,'j6_deg':180.})
        self.assertIn('wrist cable first',requests[1]['instruction'])
        self.assertIn('wrist_review.cable',requests[1]['instruction'])

    def test_wrist_twist_tolerates_missing_state(self):
        self.assertEqual(api.wrist_twist(None,[0]*6),{})
        self.assertEqual(api._q_from_state('not a state'),None)

    def test_preparation_restore_does_not_replay_pending_close(self):
        import json
        with tempfile.TemporaryDirectory() as folder:
            task=object.__new__(api.ThreadedTask)
            task.run=Path(folder)
            task.c={'resume_held':{'holder':False,'turner':False},
                    'resume_points':{'cap_destination':'measured.json'}}
            report={'steps':[{'index':1,'action':{'kind':'move'},'verdict':'returned'}],
                    'reviews':[{'corrections':[{'action':{'kind':'grip','ratio':0}}]}]}
            (task.run/'report.json').write_text(json.dumps(report))
            task.step=lambda *a,**k:self.fail('Restore must dispatch no action')
            task.restore_preparation()
            self.assertEqual(task.n,1)
            self.assertFalse(task.held['holder'])
            self.assertEqual(task.points,{'cap_destination':'measured.json'})
            self.assertEqual(len(task.report['preparation_resumes']),1)

    def test_per_arm_measurement_never_calls_relative_mapping(self):
        t=self.task()
        with tempfile.TemporaryDirectory() as d:
            t.run=Path(d);t.measurement_index=0
            t.c.update(holder={'arm':'arm2'})  # independent frames are the default
            t.c['native']['hub_root']='unused'
            t.bridge=lambda *a,**k:{'roles':{'holder':{'body':{},'cap':{}},'turner':{'cap_destination':{}}}}
            t.step=lambda *a,**k:self.fail('No inter-arm mapping or motion permitted')
            calls=[]
            def triangulate(**kw):
                calls.append(kw['arm'])
                return {'point_robot_m':[1,2,3],'arm':kw['arm']}
            with patch.object(api,'triangulate_reviewed_point',side_effect=triangulate):
                t.measure(pictures={})
            self.assertEqual(calls,['arm2','arm2','arm1'])
            self.assertEqual(t.report['measurements']['mode'],'per_arm')
            self.assertNotIn('cap',t.points)

    def test_true_vertical_direction(self):
        up=np.array([0.,.707,.707])
        self.assertEqual(api.turn_sign('open',-up,up),-1)
        self.assertEqual(api.turn_sign('close',-up,up),1)
        self.assertEqual(api.turn_sign('open',up,up),1)

    def test_snug_needs_shortfall_and_load(self):
        self.assertFalse(api.snug_observation(150,149,.02,.7)['done'])
        self.assertFalse(api.snug_observation(150,20,.02,.3)['done'])
        self.assertTrue(api.snug_observation(150,20,.02,.7)['done'])

    def test_existing_loop_stops_before_release(self):
        with tempfile.TemporaryDirectory() as d:
            backend=FakeBackend();loop=api.CapLoop(backend,d);loop.start(500)
            report=loop.run_until(actual,lambda result,state:dict(done=True,evidence='simulated load'))
            self.assertEqual(backend.calls,['turn'])
            self.assertEqual(report['status'],'complete')
            self.assertTrue(report['task_stop']['done'])

    def test_wrist_load_uses_logged_samples(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'native.log'
            p.write_text('{"phase":"baseline","torque_Nm":[0,0,0,0,0,0.02]}\n'
                         '{"phase":"motion","torque_Nm":[0,0,0,0,0,-0.61]}\n')
            result=api.wrist_load_from_receipt({'stream':{'log':str(p)}})
            self.assertEqual(result['peak_Nm'],.61)
            self.assertEqual(result['baseline_Nm'],.02)

    def test_existing_loop_resets_when_not_done(self):
        with tempfile.TemporaryDirectory() as d:
            backend=FakeBackend();loop=api.CapLoop(backend,d);loop.start(500)
            count=[]
            def stop(result,state):
                count.append(result);return dict(done=len(count)==2)
            loop.run_until(actual,stop)
            self.assertEqual(backend.calls,['turn','release','lift','rewind','lower','close','turn'])

    def test_existing_loop_resets_in_place_without_raising_the_hand(self):
        """Slack, 2026-12-11: let go, rewind where you are, take it again, turn."""
        with tempfile.TemporaryDirectory() as d:
            backend=FakeBackend(reset=api.RESET_IN_PLACE)
            loop=api.CapLoop(backend,d);loop.start(500)
            count=[]
            def stop(result,state):
                count.append(result);return dict(done=len(count)==2)
            loop.run_until(actual,stop)
            self.assertEqual(backend.calls,['turn','release','rewind','close','turn'])
            self.assertEqual(backend.pos,[0.,0.,0.])

    def test_loop_setup_leaves_no_travel_between_strokes(self):
        adapter=object.__new__(api.LoopAdapter)
        adapter.native=SimpleNamespace(up=np.array([0.,.707,.707]))
        adapter.task=SimpleNamespace(c={'reset_lift_m':.05,'stroke_deg':60})
        adapter.state=lambda:dict(ee_xyz_m=[.1,.2,.3],axis=[0.,0.,-1.],roll_deg=12.,gripper_ratio=.5)
        adapter.policy={'direction':-1,'reset':api.RESET_IN_PLACE}
        setup=adapter.setup()
        self.assertEqual(setup['reset'],api.RESET_IN_PLACE)
        np.testing.assert_allclose(setup['hover_m'],setup['anchor_m'])
        adapter.policy={'direction':-1,'reset':api.RESET_LIFT}
        lifted=adapter.setup()
        np.testing.assert_allclose(lifted['hover_m'],
            np.asarray([.1,.2,.3])+np.array([0.,.707,.707])*.05)

    def test_plan_says_the_hand_stays_on_the_cap(self):
        self.assertIn('rewind in place',api.reset_description({'reset':api.RESET_IN_PLACE}))
        self.assertIn('rewind in place',api.reset_description(None))
        self.assertIn('lift',api.reset_description({'reset':api.RESET_LIFT}))

    def test_cleanup_order_and_effort_on_exception(self):
        t=object.__new__(api.ThreadedTask);calls=[]
        class Backend:
            def phase(self,a):calls.append(('effort',a));return 1000
        t.backends=dict(turner=Backend(),holder=Backend());t.report={};t.dry=False
        t.cleanup_needed=True;t.held={};t.c={'retreat_m':.05}
        t.opening=lambda role:.46
        t.prepare_scene=lambda:None;t.measurement_index=0
        t.measure=lambda **kw:(_ for _ in ()).throw(ValueError('simulated failure'))
        t.step=lambda role,a:calls.append((role,a['kind']))
        t.review=lambda *a:{};t.save=lambda:None
        result=t.execute('close')
        self.assertEqual(calls[:6],[('turner','grip'),('turner','move'),('turner','park'),('holder','grip'),('holder','move'),('holder','park')])
        self.assertEqual([v[1]['effort_mNm'] for v in calls[6:]],[1000,1000])
        self.assertEqual(result['error'],'simulated failure')

    def test_dry_run_does_not_cleanup_or_set_effort(self):
        t=object.__new__(api.ThreadedTask);t.report={};t.dry=True
        events=[]
        t.measurement_index=0
        t.prepare_scene=lambda:events.append('choose working area')
        t.measure=lambda **kw:events.append('measure')
        t.plan=lambda operation:events.append('plan') or t.report;t.save=lambda:None
        t.c={'cap_diameter_m':.039}
        t.cleanup=lambda:self.fail('actuation in dry run')
        t.execute('close')
        self.assertEqual(events,['choose working area','measure','plan'])

    def test_scene_preparation_reuses_picture_or_completed_remeasurement(self):
        t=object.__new__(api.ThreadedTask);t.report={};t.dry=True
        t.measurement_index=0;t.save=lambda:None
        capture={'snapshot':{'source':'reviewed.json'}};measured=[]
        t.prepare_scene=lambda:t.report.update(pictures=[capture])
        t.measure=lambda **kw:measured.append(kw['pictures'])
        t.plan=lambda operation:t.report
        t.execute('open')
        self.assertEqual(measured,[capture])
        # A scene_plan already measured after its final motion: do not repeat.
        t.measurement_index=1
        t.execute('open')
        self.assertEqual(measured,[capture])

    def test_initial_review_has_arm_identity_and_actual_runtime_profile(self):
        t=self.task();t.c['holder']={'arm':'arm2'};reviews=[]
        t.backends['holder'].arm.profile['limits']={'reach_rad':[[0,1]]}
        t.review=lambda label,result:reviews.append((label,result)) or {}
        t.prepare_scene()
        context=reviews[0][1]
        self.assertEqual(context['roles']['holder']['arm'],'arm2')
        self.assertEqual(context['roles']['holder']['runtime_profile']['limits'],{'reach_rad':[[0,1]]})
        self.assertIn('hidden base or pad centre is unknown',context['instruction'])
        self.assertIn('hold_point',context['relocation_guidance'])

    def test_stopped_role_is_not_moved_by_cleanup(self):
        t=object.__new__(api.ThreadedTask);t.cleanup_needed=True
        t.stopped_roles={'turner'};t.held={};t.report={};t.c={'retreat_m':.05};calls=[]
        t.opening=lambda role:.46
        t.step=lambda role,action:calls.append((role,action['kind']))
        t.cleanup()
        self.assertEqual(calls,[('holder','grip'),('holder','move'),('holder','park')])
        self.assertIn('stop remains final',t.report['cleanup_errors'][0]['error'])

    def task(self):
        t=object.__new__(api.ThreadedTask)
        t.c={'native':{'cameras':['head','phone5']},'turner':{'arm':'arm1'},
             'cap_diameter_m':.039,'body_diameter_m':.0335,'hover_m':.06,
             'cap_jaw_above_m':-.004,'retreat_m':.06}
        t.report={};t.steps=[];t.n=0;t.scene_revision=0;t.dry=False
        t.held={'holder':True,'turner':False};t.stopped_roles=set()
        t.save=lambda:None;t.points={'cap':'old-cap.json'}
        backend=SimpleNamespace(arm=SimpleNamespace(profile={'gripper':{'max_opening_m':.1}}),
                                phase=lambda *args:{})
        t.backends={'turner':backend,'holder':backend}
        return t

    def test_opening_default_and_override_use_object_width(self):
        t=self.task()
        self.assertAlmostEqual(t.opening('turner'),.46)
        self.assertAlmostEqual(t.opening('holder'),.405)
        t.c['jaw_clearance_m']=.009
        self.assertAlmostEqual(t.opening('turner'),.48)

    def test_empty_cleanup_needs_no_object_opening_or_profile_range(self):
        t=self.task();t.cleanup_needed=True;t.held={'turner':False,'holder':False}
        calls=[]
        t.opening=lambda role:self.fail('Empty withdrawal must not need an aperture')
        t.step=lambda role,action:calls.append((role,action['kind']))
        t.cleanup()
        self.assertEqual(calls,[('turner','move'),('turner','park'),
                                ('holder','move'),('holder','park')])

    def test_empty_reservation_failure_precedes_holder_pickup(self):
        t=self.task();events=[];t.measurement_index=1
        t.c['empty_rewind_deg']=100;t.held={'holder':False,'turner':False}
        t.backends['turner'].up=np.array([0.,0.,1.])
        t.prepare_scene=lambda:events.append('scene')
        t.cleanup=lambda:None;t.review=lambda *a:{}
        def dispatch(role,action,*args):
            events.append((role,action['kind']))
            raise RuntimeError('missing verified runtime roll fields')
        t.step=dispatch
        t.grasp=lambda *a:self.fail('Tube must remain in its rack on reservation failure')
        result=t.execute('open')
        self.assertEqual(events,['scene',('turner','reserve_roll')])
        self.assertIn('missing verified runtime roll fields',result['error'])
        self.assertFalse(t.held['holder'])

    def test_turner_home_is_explicit_and_precedes_reservation(self):
        t=self.task();calls=[]
        t.backends['turner'].up=np.array([0.,0.,1.])
        t.c.update(empty_rewind_deg=100,turner_home_before_reserve=True)
        t.step=lambda role,action:calls.append((role,action))
        self.assertEqual(t.prepare_turner('open'),-1)
        self.assertEqual(calls,[('turner',{'kind':'home'}),
            ('turner',{'kind':'reserve_roll','direction':1,'angle_limit_deg':100})])

    def test_review_uses_site_camera_set_not_triangulation_list(self):
        t=self.task();calls=[]
        t.bridge=lambda kind,**kw:calls.append(kw) or {}
        t.capture('initial')
        self.assertNotIn('cameras',calls[-1])
        t.c['review_cameras']=['laptop']
        t.capture('explicit subset')
        self.assertEqual(calls[-1]['cameras'],['laptop'])

    def test_native_correction_defaults_single_pass_and_sized_recovery_opening(self):
        t=self.task();calls=[]
        t.backends['turner'].phase=lambda action,*args:calls.append(action) or {}
        t.step('turner',{'kind':'move','up_m':-.02})
        self.assertEqual(calls[0]['passes'],1)
        t.step('turner',{'kind':'recovery','phase':'approach','options':{}})
        self.assertAlmostEqual(calls[2]['options']['open_ratio'],.46)

    def test_obstacle_routes_to_rearrangement_instead_of_downward_correction(self):
        t=self.task();t.capture=lambda label:{};routed=[]
        t.bridge=lambda *a,**kw:{'finger_over_obstacle':True,
            'corrections':[{'role':'turner','action':{'kind':'move','up_m':-.03}}]}
        t.rearrange=lambda *args:routed.append(args)
        t.step=lambda *args:self.fail('obsolete downward correction dispatched')
        result=t.review('partial descent')
        self.assertTrue(result['scene_changed']);self.assertEqual(len(routed),1)

    def test_correction_batch_gets_fresh_review_before_next_action(self):
        t=self.task();t.capture=lambda label:{};calls=[]
        answers=iter([{'corrections':[
            {'role':'turner','action':{'kind':'move','up_m':.05}},
            {'role':'turner','action':{'kind':'move','up_m':-.05}}]},
            {'evidence':'Scene changed; second suggestion obsolete'}])
        t.bridge=lambda *a,**kw:next(answers)
        t.step=lambda role,action,*a:calls.append(action) or {'measured':'receipt'}
        t.review('correct')
        self.assertEqual(calls,[{'kind':'move','up_m':.05}])

    def test_scene_plan_executes_then_remeasures_and_preserves_hold_state(self):
        t=self.task();events=[]
        t.bridge=lambda kind,**kw:{'strategy':'relocate_container','phases':[
            {'role':'holder','action':{'kind':'move','up_m':.05},'held_after':True},
            {'role':'holder','action':{'kind':'move','delta_m':[.1,0,0]},'held_after':True}]}
        t.step=lambda role,action,*a:events.append(action) or {}
        t.review=lambda *a:events.append('review') or {}
        t.measure=lambda:events.append('remeasure')
        t.rearrange('obstructed',{}, {})
        self.assertEqual(events,[{'kind':'move','up_m':.05},'review',
            {'kind':'move','delta_m':[.1,0,0]},'review','remeasure'])
        self.assertTrue(t.held['holder']);self.assertEqual(t.scene_revision,1)

    def test_scene_transfer_lifts_before_crossing_and_places_without_opening(self):
        t=self.task();actions=[]
        t.bridge=lambda *a,**kw:{'strategy':'relocate_container','transfer':{
            'role':'holder','target_report':'measured-destination.json','lift_m':.06}}
        t.step=lambda role,action,*a:actions.append((role,action)) or {}
        t.review=lambda *a:{};t.measure=lambda:None
        t.rearrange('crowded scene',{}, {})
        self.assertEqual(actions,[
            ('holder',{'kind':'move','up_m':.06}),
            ('holder',{'kind':'move','target_report':'measured-destination.json','jaw_above_m':.06}),
            ('holder',{'kind':'move','target_report':'measured-destination.json','jaw_above_m':0.})])
        self.assertTrue(t.held['holder'])

    def test_dry_scene_plan_plans_phases_without_claiming_new_measurement(self):
        t=self.task();t.dry=True;calls=[]
        t.bridge=lambda *a,**kw:{'strategy':'move_obstacle','phases':[
            {'role':'turner','action':{'kind':'move','up_m':.05}}]}
        t.backends['turner'].phase=lambda action,dry=False:calls.append((action,dry)) or {}
        t.measure=lambda:self.fail('cannot measure hypothetical moved scene')
        t.rearrange('initial',{}, {})
        self.assertTrue(calls[0][1])
        self.assertTrue(t.report['remeasure_after_planned_rearrangement'])

    def test_changed_scene_restarts_hover_with_new_target_before_descent(self):
        t=self.task();events=[];changed=False
        t.refresh_cap=lambda **kw:'cap'
        def review(role,point,diameter,label):
            nonlocal changed
            events.append(label)
            if 'hover:' in label and not changed:
                changed=True;t.scene_revision+=1;t.points['cap']='new-cap.json'
        t.approach_review=review
        t.step=lambda role,action,*a:events.append(action) or {}
        t.review=lambda *a:{}
        t.grasp('turner','cap',.039,2000)
        moves=[x for x in events if isinstance(x,dict) and x['kind']=='move']
        self.assertEqual([(x['target_report'],x['jaw_above_m']) for x in moves],
            [('old-cap.json',.06),('new-cap.json',.06),('new-cap.json',-.004)])
        first_move=next(i for i,x in enumerate(events) if isinstance(x,dict) and x['kind']=='move')
        self.assertEqual(events[0],'turner approach scene')
        self.assertIn('turner hover: inspect before descent',events[first_move+1:])

    def test_turner_measures_after_scene_review_before_its_first_move(self):
        t=self.task();events=[]
        picture={'snapshot':{'source':'held-now.json'}}
        def scene(*args):
            events.append('scene');t.report['pictures']=[picture]
        def refresh(**kw):
            self.assertIs(kw['pictures'],picture)
            events.append('measure');t.points['cap']='observed-now.json';return 'cap'
        t.approach_review=scene;t.refresh_cap=refresh
        t.step=lambda role,action,*a:events.append(action) or {}
        t.review=lambda *a:{}
        t.grasp('turner','old-planned-hold.json',.039,2000)
        self.assertEqual(events[:2],['scene','measure'])
        moves=[x for x in events if isinstance(x,dict) and x['kind']=='move']
        self.assertEqual([x['target_report'] for x in moves],['observed-now.json']*2)

    def test_cap_handoff_reuses_review_and_only_replaces_cap(self):
        t=self.task();calls=[];t.measurement_index=0
        t.c['reference_arm']='arm2'  # stale legacy setting cannot change default frame
        t.c['native']['hub_root']='/unused/offline-hub'
        t.points['base']='preserved-source.json'
        picture={'snapshot':{'source':'fresh.json'}}
        t.bridge=lambda kind,**kw:calls.append((kind,kw)) or {'points':{
            'cap':{'cameras':{'a':[.2,.3],'b':[.4,.5]}}}}
        t.capture=lambda *a:self.fail('unneeded duplicate capture')
        with tempfile.TemporaryDirectory() as d:
            t.run=Path(d)
            def measured(**kw):
                self.assertEqual(kw['arm'],'arm1')
                kw['output'].mkdir()
                api.dump(kw['output']/'report.json',{'point_robot_m':[1,2,3]})
                return {'point_robot_m':[1,2,3]}
            with patch.object(api,'triangulate_reviewed_point',side_effect=measured):
                self.assertEqual(t.refresh_cap(pictures=picture),'cap')
            self.assertEqual(calls[0][1]['required'],['cap'])
            self.assertIsNone(calls[0][1]['points'])
            self.assertEqual(t.points['base'],'preserved-source.json')
            self.assertNotEqual(t.points['cap'],'old-cap.json')
            self.assertEqual(t.report['cap_handoffs'][0]['previous_target'],'old-cap.json')

    def test_cap_handoff_keeps_existing_relative_measurement_for_other_reference(self):
        t=self.task();t.c['reference_arm']='arm2';calls=[]
        t.c['measurement_frame_mode']='relative'  # legacy mode is explicit
        t.measure=lambda **kw:calls.append(kw)
        picture={'snapshot':{'source':'current.json'}}
        self.assertEqual(t.refresh_cap(pictures=picture),'cap')
        self.assertEqual(calls,[{'pictures':picture}])


    def _probe_adapter(self, rise_m, load_Nm, clear=True, folder=None, answer=None):
        """One opening stroke's lift test: the hand rises `rise_m` against `load_Nm`.

        The first commanded move is the probe and under-travels to `rise_m`;
        every later move goes exactly as asked, so the measured return is read
        from the same simulated pose the lift left behind.
        """
        steps, reviews, pose = [], [], dict(z=1., load=0.)
        folder = Path(folder or tempfile.mkdtemp())
        def step(role, action, label=None):
            steps.append(action)
            if action.get('kind') == 'move':
                pose['z'] += rise_m if len(steps) == 1 else action['up_m']
                if len(steps) == 1:
                    pose['load'] = load_Nm
            return {}
        adapter = object.__new__(api.LoopAdapter)
        adapter.operation = 'open'
        adapter.native = SimpleNamespace(up=np.array([0., 0., 1.]))
        adapter.arm = SimpleNamespace(state=lambda: dict(ee_xyz_m=[0., 0., pose['z']],
            torque_Nm=[0, 1.+pose['load'], -1., 0, 0, 0], gripper_ratio=.1))
        adapter.config = {'arm': 'arm2', 'cap_operation': 'open',
                          'cap_rotation_ledger': str(folder/'cap_rotation.json')}
        adapter.task = SimpleNamespace(c={}, run=folder, report={}, step=step,
            review=lambda label, result=None: reviews.append(label) or
                   dict({'cap_clear_of_mouth': clear}, **(answer or {})))
        return adapter, steps, reviews

    def test_opening_keeps_a_free_cap_instead_of_letting_go(self):
        # 2026-12-03, a collaborator on the opening video: a cap that comes free near the end of a stroke and is
        # then let go rolls off. A free cap rises with the hand: keep it, lift clear, confirm in the pictures.
        adapter, steps, reviews = self._probe_adapter(.003, .05)
        decision = adapter.stop_condition({'achieved_angle_deg': 150.}, {})
        self.assertTrue(decision['done'] and decision['probe']['free'])
        self.assertAlmostEqual(steps[0]['up_m'], api.PROBE_LIFT_M)
        self.assertAlmostEqual(steps[1]['up_m'], api.OPEN_LIFT_M - .003)
        self.assertEqual(len(reviews), 1)
        self.assertEqual(len(steps), 2)                              # a clear cap is not put back down

    def test_a_loaded_opening_lift_is_still_photographed_before_it_goes_back_down(self):
        # Slack, 2026-12-11, under the "Opening the flask's cap" video:
        # 「開ける: その場で少し回す→掴んだまま上げる→上がらなかったら元の位置に戻る→開いて戻す→
        # つかみなおす。カメラの確認はもちろんいつもする」. The load may shorten the lift; it may
        # never skip the look. Before this, a loaded probe returned with review 'skipped'.
        with tempfile.TemporaryDirectory() as d:
            adapter, steps, reviews = self._probe_adapter(.0005, 1.2, clear=False, folder=d)
            decision = adapter.stop_condition({'achieved_angle_deg': 150.}, {})
            self.assertFalse(decision['done'] or decision['probe']['free'])
            self.assertEqual(len(reviews), 1)                        # the pictures were looked at
            self.assertNotIn('skipped', decision['review'])
            self.assertAlmostEqual(steps[0]['up_m'], api.PROBE_LIFT_M)
            self.assertEqual(len(steps), 2)                          # probe, then back down
            self.assertAlmostEqual(steps[1]['up_m'], -.0005)         # back down by what it rose
            record = json.loads((Path(d)/'cap_rotation.json').read_text())
            self.assertEqual(record['lifts'][-1]['cap_clear_of_mouth'], False)
            self.assertAlmostEqual(record['lifts'][-1]['rose_m'], .0005)
            self.assertFalse(record['summary']['lift']['confirmed'])

    def test_a_loaded_lift_the_pictures_call_clear_keeps_the_cap(self):
        # The load said threads, the pictures said the cap is off: the pictures decide.
        adapter, steps, reviews = self._probe_adapter(.0005, 1.2, clear=True)
        decision = adapter.stop_condition({'achieved_angle_deg': 150.}, {})
        self.assertTrue(decision['done'])
        self.assertEqual(len(steps), 1)                              # nothing put it back down

    def test_opening_lift_records_what_the_pictures_saw_in_the_shared_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            adapter, steps, reviews = self._probe_adapter(
                .0017, .04, clear=False, folder=d, answer={'something_fell': True, 'body_came_up': True})
            decision = adapter.stop_condition({'achieved_angle_deg': 150.}, {})
            self.assertTrue(decision['open_lift']['something_fell'])
            self.assertTrue(decision['open_lift']['body_came_up'])
            record = json.loads((Path(d)/'cap_rotation.json').read_text())
            self.assertEqual(record['operation'], 'open')
            self.assertEqual(record['lifts'][-1]['body_came_up'], True)
            self.assertEqual(record['summary']['lift_tests'], 1)

    def test_existing_loop_never_releases_after_a_free_probe(self):
        with tempfile.TemporaryDirectory() as d:
            backend = FakeBackend(); loop = api.CapLoop(backend, d); loop.start(500)
            adapter, steps, reviews = self._probe_adapter(.003, .05, folder=d)
            loop.run_until(actual, adapter.stop_condition)
            self.assertEqual(backend.calls, ['turn'])               # no 'release' after the turn

    def test_measured_low_load_undertravel_does_not_release_cap(self):
        # Actual second-attempt probe readings; the third cap was already free.
        for rise,load in [(0.001201743696,.066),(0.001767428798,.033),(0.001767541462,.044)]:
            with self.subTest(rise=rise), tempfile.TemporaryDirectory() as d:
                backend=FakeBackend();loop=api.CapLoop(backend,d);loop.start(500)
                adapter,steps,reviews=self._probe_adapter(rise,load,folder=d)
                loop.run_until(actual,adapter.stop_condition)
                self.assertEqual(backend.calls,['turn'])
                self.assertEqual(len(reviews),1)
                self.assertAlmostEqual(steps[1]['up_m'],api.OPEN_LIFT_M-rise)
                self.assertNotIn('pressing',steps[1])

    def test_failed_retained_lift_returns_measured_travel_not_request(self):
        adapter,steps,reviews=self._probe_adapter(.0017,.04,clear=False)
        old=adapter.arm.state;calls=[]
        def state():
            calls.append(1)
            return old() if len(calls)<3 else {'ee_xyz_m':[0,0,1.006]}
        adapter.arm.state=state
        result=adapter.stop_condition({}, {})
        self.assertFalse(result['done'])
        self.assertAlmostEqual(steps[-1]['up_m'],-.006)

    def _close_adapter(self, folder, achieved_deg, rose_m=.0198, body_came_up=True,
                       body_supported=True):
        """A tightening stroke and the pictures that judge it; no arm, no hub."""
        steps, reviews = [], []
        answers = iter([{'cap_seated': True, 'body_stationary': True,
                         **({'body_supported': True} if body_supported else {})},
                        {} if body_came_up is None else {'body_came_up': body_came_up}])
        states = iter([dict(ee_xyz_m=[0., 0., 1.]), dict(ee_xyz_m=[0., 0., 1.+rose_m]),
                       dict(ee_xyz_m=[0., 0., 1.+rose_m])])
        adapter = object.__new__(api.LoopAdapter)
        adapter.operation = 'close'
        adapter.native = SimpleNamespace(up=np.array([0., 0., 1.]))
        adapter.arm = SimpleNamespace(state=lambda: next(states))
        adapter.config = {'arm': 'arm2', 'cap_operation': 'close',
                          'cap_rotation_ledger': str(Path(folder)/'cap_rotation.json')}
        adapter.task = SimpleNamespace(c={'hold_effort_mNm': 1000, 'body_diameter_m': .03},
            run=Path(folder), report={}, held={'holder': True, 'turner': True},
            opening=lambda role, diameter=None: .46,
            step=lambda role, action, label=None: steps.append((role, action)),
            review=lambda label, result=None: reviews.append(label) or next(answers))
        result = {'requested_angle_deg': 150., 'achieved_angle_deg': achieved_deg,
                  'before': {'torque_Nm': [0.]*5+[.02]}, 'after': {'torque_Nm': [0.]*5+[.7]},
                  'wrist_load': {'peak_Nm': .7}}
        return adapter, result, steps, reviews

    def test_tightening_turns_in_place_and_does_not_lift_before_it_seems_home(self):
        # Slack, 2026-12-11: while closing, turn in place; lift only when it seems done.
        with tempfile.TemporaryDirectory() as d:
            adapter, result, steps, reviews = self._close_adapter(d, 149.)
            decision = adapter.stop_condition(result, {})
            self.assertFalse(decision['done'])
            self.assertEqual(steps, [])                      # nothing lifted between strokes
            self.assertEqual(len(reviews), 1)
            self.assertNotIn('close_lift', decision)

    def test_closing_lift_happens_once_and_only_the_body_rising_closes_it(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            adapter, result, steps, reviews = self._close_adapter(d, 20.)
            decision = adapter.stop_condition(result, {})
            self.assertTrue(decision['done'])
            self.assertEqual([role for role, _ in steps], ['holder', 'turner', 'turner'])
            self.assertEqual(steps[0][1]['ratio'], .46)       # the standing body is let go first
            self.assertAlmostEqual(steps[1][1]['up_m'], api.CLOSE_LIFT_M)
            self.assertAlmostEqual(steps[2][1]['up_m'], -.0198)   # set down by its measured rise
            self.assertIn('closing lift: did the body come up with the cap?', reviews)
            record = json.loads((Path(d)/'cap_rotation.json').read_text())
            self.assertTrue(record['judged_ready'])
            self.assertEqual(record['lifts'][-1]['body_came_up'], True)
            self.assertTrue(record['summary']['lift']['confirmed'])

    def test_a_closing_lift_that_leaves_the_body_down_keeps_turning(self):
        import json
        for came_up in (False, None):                        # false, or a reviewer who cannot tell
            with self.subTest(body_came_up=came_up), tempfile.TemporaryDirectory() as d:
                adapter, result, steps, reviews = self._close_adapter(d, 20., body_came_up=came_up)
                decision = adapter.stop_condition(result, {})
                self.assertFalse(decision['done'])           # no closed cap is claimed
                self.assertAlmostEqual(steps[2][1]['up_m'], -.0198)
                self.assertEqual(steps[3][1]['ratio'], 0.)   # the body is held again for the next stroke
                self.assertTrue(adapter.task.held['holder'])
                summary = json.loads((Path(d)/'cap_rotation.json').read_text())['summary']
                self.assertFalse(summary['lift']['confirmed'])
                self.assertEqual(summary['lift_tests'], 1)

    def test_no_lift_while_the_holder_still_grips_an_unreviewed_body(self):
        # The lift would measure the holder's grip, not the threads.
        with tempfile.TemporaryDirectory() as d:
            adapter, result, steps, reviews = self._close_adapter(d, 20., body_supported=False)
            decision = adapter.stop_condition(result, {})
            self.assertEqual(steps, [])
            self.assertIn('standing on its own support', decision['close_lift']['skipped'])
            self.assertTrue(adapter.task.held['holder'])

    def test_loaded_travel_uses_attachment_monitor_but_pressing_probe_does_not(self):
        t=self.task();calls=[]
        t.backends['holder'].phase=lambda action,*args:calls.append(action) or {}
        t.step('holder',{'kind':'move','up_m':.05})
        self.assertTrue(calls[0]['verified_payload'])
        t.step('holder',{'kind':'move','up_m':.003,'pressing':True})
        self.assertNotIn('verified_payload',calls[2])

    def test_reset_defaults_to_existing_full_orientation_path(self):
        adapter=object.__new__(api.LoopAdapter);calls=[]
        adapter.arm=SimpleNamespace(ee=lambda:np.array([1.,2.,3.]))
        adapter.task=SimpleNamespace(c={},run=Path('/unused'),
            step=lambda role,action:calls.append(action) or {})
        adapter.lift([1.,2.,3.025])
        self.assertEqual(calls[0]['kind'],'recovery')
        self.assertEqual(calls[0]['phase'],'move')
        np.testing.assert_allclose(calls[0]['delta_m'],[0,0,.025])

    def test_exception_correction_reuses_its_completed_review(self):
        t=self.task();captures=[]
        t.capture=lambda label:captures.append(label) or {}
        answer={'continue_after_correction':True,'evidence':'corrected and inspected'}
        t.bridge=lambda *a,**kw:{'corrections':[{'role':'turner','action':{'kind':'move','up_m':.02}}]}
        t.step=lambda *a:{'recovered_by_review':answer}
        self.assertIs(t.review('failed approach'),answer)
        self.assertEqual(captures,['failed approach'])

    def test_per_arm_open_dry_plan_does_not_invent_future_turner_target(self):
        t=self.task();t.run=Path('/unused');t.points={'cap_destination':'table.json'}
        t.c.update(holder_tilt_deg=60,turner_tilt_deg=0,stroke_deg=120,total_deg=720)
        moves=[];t.target_move=lambda *a,**kw:moves.append((a,kw))
        report=t.plan('open')
        self.assertEqual(len(moves),1)
        self.assertEqual(moves[0][0][0],'holder')
        self.assertTrue(report['conditional_plan']['turner_measurement_after_holder_arrival'])

    def test_relative_measure_takes_the_body_low_on_it_by_default(self):
        # 2026-12-11 Slack: the body grips sat too high. base + 0.3*(mouth-base),
        # measured this run, unless the run asks for its own share.
        import json
        measured={'mouth':[0.,0.,.09],'base':[0.,0.,.01]}
        for asked,height in ((None,.034),(.5,.05)):
            with self.subTest(body_grip_fraction=asked),tempfile.TemporaryDirectory() as d:
                t=self.task();t.measurement_index=0
                t.c.update(holder={'arm':'arm2'},measurement_frame_mode='relative')
                t.c['native']['hub_root']='/unused'
                if asked is not None:t.c['body_grip_fraction']=asked
                t.bridge=lambda kind,**kw:{'points':{name:{'cameras':{'head':{},'phone5':{}}}
                    for name in ('mouth','base','cap','holder_jaw','holder_shaft')}}
                def measured_point(*,hub_root,selections,output,arm):
                    point=measured.get(Path(output).name.split('measured-')[-1],[0.,0.,.05])
                    Path(output).mkdir(parents=True)
                    (Path(output)/'report.json').write_text(json.dumps({'point_robot_m':point}))
                    return {'point_robot_m':point}
                def relative_step(role,action,label=None):
                    out=Path(action['output']);out.mkdir(parents=True)
                    (out/'report.json').write_text(json.dumps(
                        {'point_robot_m':[0.,0.,.09],
                         'reference_to_native_rotation':np.eye(3).tolist()}))
                    return {}
                t.step=relative_step;t.run=Path(d)
                with patch.object(api,'triangulate_reviewed_point',measured_point):
                    t.measure(pictures={})
                body=json.loads((Path(d)/'body-point.json').read_text())
                self.assertAlmostEqual(body['point_robot_m'][2],height)
                self.assertEqual(body['body_grip_fraction'],asked or .3)
                self.assertAlmostEqual(body['measured_base_to_mouth_m'],.08)
                self.assertEqual(t.report['measurements']['body_grip_fraction'],asked or .3)

    def test_per_arm_selection_asks_for_a_landmark_low_on_the_body(self):
        t=self.task();t.c['holder']={'arm':'arm2'};t.measurement_index=0
        requests=[]
        t.bridge=lambda kind,**kw:requests.append(kw) or {'roles':{}}
        with tempfile.TemporaryDirectory() as d:
            t.run=Path(d);t.measure(pictures={})
        self.assertEqual(requests[0]['body_grip_fraction'],.3)
        self.assertIn('not on the neck or the shoulder',requests[0]['instruction'])

    def test_holder_approach_review_carries_the_low_hold_rule(self):
        t=self.task();t.capture=lambda label:{};requests=[]
        t.bridge=lambda kind,**kw:requests.append(kw) or {}
        t.approach_review('holder','native-body.json',.0335,'holder approach scene')
        t.approach_review('turner','cap.json',.039,'turner approach scene')
        self.assertIn('not on the neck or the shoulder',requests[0]['result']['instruction'])
        self.assertNotIn('neck',requests[1]['result']['instruction'])

    def test_per_arm_close_requests_mouth_and_loose_cap_in_turner_frame(self):
        t=self.task();t.c['holder']={'arm':'arm2'};t.measurement_index=0
        t.report['operation']='close';requests=[]
        t.bridge=lambda kind,**kw:requests.append(kw) or {'roles':{}}
        with tempfile.TemporaryDirectory() as d:
            t.run=Path(d);t.measure(pictures={})
        self.assertEqual(requests[0]['required_by_role']['turner'],['mouth','cap'])

    def test_loop_release_uses_same_object_sized_opening(self):
        calls=[];adapter=object.__new__(api.LoopAdapter)
        adapter.task=SimpleNamespace(opening=lambda role:.46,
            step=lambda role,action:calls.append(action))
        adapter.release()
        self.assertEqual(calls,[{'kind':'grip','ratio':.46}])


if __name__=='__main__':unittest.main()
