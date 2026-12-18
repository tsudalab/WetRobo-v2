"""Offline sequence/stop tests; no imports connect to an arm."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
import threaded_cap as api
from test_cap_loop import FakeBackend, actual


class Tests(unittest.TestCase):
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

    def test_cleanup_order_and_effort_on_exception(self):
        t=object.__new__(api.ThreadedTask);calls=[]
        class Backend:
            def phase(self,a):calls.append(('effort',a));return 1000
        t.backends=dict(turner=Backend(),holder=Backend());t.report={};t.dry=False
        t.cleanup_needed=True;t.held={};t.c={'retreat_m':.05}
        t.opening=lambda role:.46
        t.measure=lambda:(_ for _ in ()).throw(ValueError('simulated failure'))
        t.step=lambda role,a:calls.append((role,a['kind']))
        t.review=lambda *a:{};t.save=lambda:None
        result=t.execute('close')
        self.assertEqual(calls[:6],[('turner','grip'),('turner','move'),('turner','park'),('holder','grip'),('holder','move'),('holder','park')])
        self.assertEqual([v[1]['effort_mNm'] for v in calls[6:]],[1000,1000])
        self.assertEqual(result['error'],'simulated failure')

    def test_dry_run_does_not_cleanup_or_set_effort(self):
        t=object.__new__(api.ThreadedTask);t.report={};t.dry=True
        events=[]
        t.measure=lambda:events.append('measure')
        t.plan=lambda operation:events.append('plan') or t.report;t.save=lambda:None
        t.c={'cap_diameter_m':.039}
        t.approach_review=lambda *args:events.append('choose working area')
        t.cleanup=lambda:self.fail('actuation in dry run')
        t.execute('close')
        self.assertEqual(events,['measure','choose working area','plan'])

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


    def _probe_adapter(self, rise_m, load_Nm, clear=True):
        steps, reviews = [], []
        states = iter([dict(ee_xyz_m=[0., 0., 1.], torque_Nm=[0, 1., -1., 0, 0, 0], gripper_ratio=.1),
                       dict(ee_xyz_m=[0., 0., 1. + rise_m], torque_Nm=[0, 1. + load_Nm, -1., 0, 0, 0], gripper_ratio=.1)])
        adapter = object.__new__(api.LoopAdapter)
        adapter.operation = 'open'
        adapter.native = SimpleNamespace(up=np.array([0., 0., 1.]))
        adapter.arm = SimpleNamespace(state=lambda: next(states))
        adapter.task = SimpleNamespace(c={}, step=lambda role, action, label=None: steps.append(action),
                                       review=lambda label, result=None: reviews.append(label) or {'cap_clear_of_mouth': clear})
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

    def test_opening_lets_go_only_a_cap_still_on_its_threads(self):
        adapter, steps, reviews = self._probe_adapter(.0005, 1.2)
        decision = adapter.stop_condition({'achieved_angle_deg': 150.}, {})
        self.assertFalse(decision['done'] or decision['probe']['free'])
        self.assertAlmostEqual(steps[1]['up_m'], -.0005)            # back down by what it rose
        self.assertEqual(reviews, [])                                # no picture review for a threaded cap

    def test_existing_loop_never_releases_after_a_free_probe(self):
        with tempfile.TemporaryDirectory() as d:
            backend = FakeBackend(); loop = api.CapLoop(backend, d); loop.start(500)
            adapter, steps, reviews = self._probe_adapter(.003, .05)
            loop.run_until(actual, adapter.stop_condition)
            self.assertEqual(backend.calls, ['turn'])               # no 'release' after the turn

    def test_loop_release_uses_same_object_sized_opening(self):
        calls=[];adapter=object.__new__(api.LoopAdapter)
        adapter.task=SimpleNamespace(opening=lambda role:.46,
            step=lambda role,action:calls.append(action))
        adapter.release()
        self.assertEqual(calls,[{'kind':'grip','ratio':.46}])


if __name__=='__main__':unittest.main()
