"""Robot-free schema, failure, evidence and open-vocabulary pipeline tests."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import subprocess

import object_pipeline as api
from scene_reasoner import json_object,ClaudeSceneReasoner


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.settings=api.read_json(Path(api.__file__).with_name('object_profiles.json'))
        selection=dict(box=[.1,.1,.8,.8],points=[[.4,.4],[.9,.9]],labels=[1,0],use_depth=True)
        self.plan=dict(found=True,reason='synthetic visible evidence',specialization='generic',
            object=dict(name='novel_object',label='unseen curved tool',transparent=False),
            reference_camera='one',table_point=[.9,.9],cameras={'one':selection},parts=[])
        self.manifest=dict(cameras={'one':dict(metric_usable=True,image='synthetic.png',sha256='synthetic')})

    def test_unknown_class_keeps_observed_surface(self):
        measured,completed=api.prepare_specs(self.plan,self.manifest,self.settings,'auto')
        self.assertEqual(measured['object']['name'],'novel_object')
        self.assertEqual(completed['parts'][0]['kind'],'observed_mesh')
        self.assertNotIn('size_xyz_m',completed['parts'][0])

    def test_unimplemented_prose_correction_is_not_silently_applied(self):
        self.plan['depth_policy']='make the background disappear'
        with self.assertRaisesRegex(ValueError,'Unsupported plan fields'):
            api.prepare_specs(self.plan,self.manifest,self.settings,'generic')

    def test_resume_keeps_previous_attempt_receipt_and_geometry_directory(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);(root/'round-00').mkdir();(root/'round-00'/'evidence.txt').write_text('old evidence')
            (root/'pipeline.json').write_text(json.dumps(dict(target='old',status='partial')))
            with patch('object_pipeline.image_manifest',return_value=self.manifest),patch('object_pipeline.scene.audit_frames',return_value={}):
                api.reconstruct_object(target='new absent',output=root,hub_root=root,scene_root=root,capture=root,
                    reasoner=lambda *a:dict(found=False,reason='not seen'),resume=True)
            previous=list((root/'history').glob('*.json'))
            self.assertEqual(len(previous),1)
            self.assertEqual(json.loads(previous[0].read_text())['target'],'old')
            self.assertEqual((root/'round-00'/'evidence.txt').read_text(),'old evidence')

    def test_plane_landmarks_use_existing_api_and_keep_its_verdict(self):
        self.manifest['cameras']['one']['size']=[101,201]
        self.manifest['cameras']['two']=dict(size=[301,401])
        completed=dict(parts=[dict(name='plate',plane_landmarks=[dict(name='corner',review='same visible corner',
            points=dict(one=[.2,.3],two=[.4,.5]))])])
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            receipt=dict(landmarks=[dict(usable_candidate=False)],median_height_m=.2)
            with patch('object_pipeline.scene.triangulate_landmarks',return_value=receipt) as triangulate:
                result=api.measure_plane_landmarks(root,completed,self.manifest,root,root,root,self.settings)
            spec=triangulate.call_args.args[1]
            self.assertEqual(spec['landmarks'][0]['pixels_uv'],dict(one=[20.,60.],two=[120.,200.]))
            self.assertNotIn('height_evidence',completed['parts'][0])
            self.assertFalse(result['plate']['landmarks'][0]['usable_candidate'])

    def test_resume_uses_mask_repair_before_a_later_geometry_failure(self):
        revised=dict(self.plan,reason='corrected image selections')
        prior=dict(stages=[dict(name='mask_review-0',result=dict(revised_plan=revised)),
                           dict(name='plane_landmarks-0',status='error')])
        self.assertEqual(api.latest_reviewed_plan(prior,self.plan),revised)

    def test_landmark_defaults_match_existing_native_api_contract(self):
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'cap/cap_rotation'))
        from triangulate_reviewed_point import triangulate_reviewed_point
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            # Exercise the real lower function through argument checks, without
            # cameras or an arm: a missing selection file is the expected stop.
            with patch.dict(sys.modules,{'hub':SimpleNamespace(vision=SimpleNamespace())}),self.assertRaises(FileNotFoundError):
                triangulate_reviewed_point(hub_root=root,
                    selections=root/'missing.json',output=root/'result',**self.settings['landmarks'])

    def test_specialization_is_data_not_fixed_geometry(self):
        a,b=api.prepare_specs(self.plan,self.manifest,self.settings,'microscope')
        self.assertEqual(b['specialization'],'microscope')
        self.assertEqual(b['parts'][0]['name'],'surface')
        self.assertFalse(any(k in str(self.settings['specializations']) for k in ['0.184','capture02','parts03']))

    def test_reviewed_native_parts_remeasure_height_instead_of_replaying_it(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);self.manifest['cameras']['one']['size']=[101,201]
            self.manifest['cameras']['two']=dict(sha256='second',size=[201,101])
            (root/'selection.json').write_text(json.dumps(dict(table_point=[.9,.9],cameras=self.plan['cameras'])))
            part=dict(name='plate',label='plate',kind='observed_mesh',role='horizontal_surface',
                box=[.1,.1,.8,.8],points=[[.4,.4]],labels=[1],color='#334455',
                height_evidence='/old/height.json',thickness_basis='explicit plate hypothesis')
            (root/'parts.json').write_text(json.dumps(dict(camera='one',parts=[part])))
            (root/'landmarks.json').write_text(json.dumps(dict(landmarks=[dict(name='corner',review='same corner',
                pixels_uv=dict(one=[20,60],two=[40,30]))])))
            bundle=dict(image_sha256={'one':'synthetic','two':'second'},selection=str(root/'selection.json'),
                parts=str(root/'parts.json'),landmarks=str(root/'landmarks.json'),landmark_part='plate',
                review='reviewed image evidence',object=self.plan['object'])
            plan=api.reviewed_structural_plan(bundle,root,self.manifest)
            self.assertNotIn('height_evidence',plan['parts'][0])
            self.assertEqual(plan['parts'][0]['plane_landmarks'][0]['points'],dict(one=[.2,.3],two=[.2,.3]))
            self.assertEqual(plan['parts'][0]['note'],'explicit plate hypothesis')

    def test_changed_image_replaces_old_annotations_with_fresh_reasoning(self):
        calls=[]
        def reasoner(stage,*args):calls.append(stage);return dict(found=False,reason='not visible now')
        bundle=dict(image_sha256={'one':'different'},plan=self.plan)
        with tempfile.TemporaryDirectory() as root:
            with patch('object_pipeline.image_manifest',return_value=self.manifest),patch('object_pipeline.scene.audit_frames',return_value={}):
                result=api.reconstruct_object(target='object',output=root,hub_root=root,scene_root=root,capture=root,
                    reviewed_plan=bundle,completion_style='structural',reasoner=reasoner)
            self.assertEqual(result['status'],'not_found')
            self.assertEqual(calls,['plan'])
            self.assertEqual(result['plan_source'],'fresh visual plan after image mismatch')

    def test_detail_images_keep_raw_coordinates_and_pixels(self):
        import numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);(root/'one').mkdir();(root/'parts_masks').mkdir()
            pixels=np.arange(9*9*3,dtype=np.uint8).reshape(9,9,3)
            Image.fromarray(pixels).save(root/'one'/'raw.png')
            Image.fromarray(pixels).save(root/'parts_masks'/'plate-overlay.png')
            self.manifest['cameras']['one']['size']=[9,9]
            completed=dict(camera='one',parts=[dict(name='plate',role='horizontal_surface',box=[.25,.25,.75,.75])])
            details=api.part_review_details(root,completed,self.manifest,root,scale=1)
            self.assertEqual(details[0]['box'],[2,2,6,6])
            np.testing.assert_array_equal(np.array(Image.open(details[0]['image'])),pixels[2:6,2:6])
            self.assertEqual(details[0]['raw_image_size'],[9,9])

    def test_part_can_choose_another_camera(self):
        self.manifest['cameras']['two']=dict(metric_usable=True)
        self.plan['cameras']['two']=copy.deepcopy(self.plan['cameras']['one'])
        self.plan['parts']=[dict(name='body',label='body',kind='observed_mesh',role='observed_complex',
            camera='two',color='#112233',**{k:self.plan['cameras']['one'][k] for k in ('box','points','labels')})]
        _,spec=api.prepare_specs(self.plan,self.manifest,self.settings,'generic')
        self.assertEqual(spec['parts'][0]['camera'],'two')

    def test_bad_calibration_does_not_become_a_transform(self):
        self.manifest['cameras']['one']['metric_usable']=False
        with self.assertRaisesRegex(ValueError,'accepted metric transform'):
            api.prepare_specs(self.plan,self.manifest,self.settings,'generic')

    def test_wrong_pixel_scale_is_reported(self):
        self.plan['cameras']['one']['box']=[20,40,100,140]
        with self.assertRaisesRegex(ValueError,'normalized'):
            api.prepare_specs(self.plan,self.manifest,self.settings,'generic')

    def test_json_does_not_execute_or_guess_extra_text(self):
        self.assertEqual(json_object('```json\n{"found": false}\n```'),{'found':False})
        with self.assertRaises(ValueError):json_object('Some prose {"found":true}')

    def test_absent_object_returns_no_fabricated_geometry(self):
        with tempfile.TemporaryDirectory() as root:
            with patch('object_pipeline.image_manifest',return_value=self.manifest),patch('object_pipeline.scene.audit_frames',return_value={}),\
                 patch('object_pipeline.scene.build_model') as build:
                result=api.reconstruct_object(target='absent teapot',output=root,hub_root=root,scene_root=root,
                    capture=root,reasoner=lambda *a:dict(found=False,reason='not visible'))
            self.assertEqual(result['status'],'not_found');build.assert_not_called()
            self.assertFalse(result['motion_ready']);self.assertFalse(result['artifacts'])
            self.assertTrue((Path(root)/'pipeline.json').exists())

    def test_search_before_absent_result_is_composed_and_retained(self):
        with tempfile.TemporaryDirectory() as root:
            with patch('object_pipeline.image_manifest',return_value=self.manifest),\
                 patch('object_pipeline.scene.audit_frames',return_value={}),\
                 patch('object_pipeline.search_related_apis',return_value={'results':['existing_api']}) as search:
                result=api.reconstruct_object(target='absent',output=root,hub_root=root,scene_root=root,capture=root,
                    reasoner=lambda *a:dict(found=False),api_query='reconstruct',api_search_first=True)
            self.assertEqual(result['stages'][0]['name'],'api_search')
            self.assertEqual(result['related_apis']['results'],['existing_api'])
            search.assert_called_once()

    def test_provider_failure_retains_report_and_input(self):
        with tempfile.TemporaryDirectory() as root:
            with patch('object_pipeline.image_manifest',return_value=self.manifest),patch('object_pipeline.scene.audit_frames',return_value={}):
                result=api.reconstruct_object(target='object',output=root,hub_root=root,scene_root=root,
                    capture=root,reasoner=lambda *a:(_ for _ in ()).throw(TimeoutError('test timeout')))
            self.assertEqual(result['status'],'error')
            self.assertEqual(result['stages'][-1]['status'],'error')
            self.assertIn('input',result)
            self.assertTrue((Path(root)/'error.txt').exists())

    def test_review_timeout_keeps_completed_geometry_links(self):
        def reasoner(stage,*args):
            if stage=='plan':return self.plan
            if stage=='mask_review':return dict(verdict='accept',issues=[])
            raise TimeoutError('synthetic final review timeout')
        with tempfile.TemporaryDirectory() as root:
            with patch('object_pipeline.image_manifest',return_value=self.manifest),\
                 patch('object_pipeline.scene.audit_frames',return_value={}),\
                 patch('object_pipeline.segmentation_stage',return_value=({},dict(specialization='generic',parts=[]),dict(parts={},images=[]))),\
                 patch('object_pipeline.scene.build_model',return_value=dict(counts={'unknown':1})),\
                 patch('object_pipeline.scene.complete_parts',return_value=dict(parts=[],projection_reviews={})):
                result=api.reconstruct_object(target='test object',output=root,hub_root=root,scene_root=root,
                    capture=root,reasoner=reasoner,max_rounds=1)
            self.assertEqual(result['status'],'partial')
            self.assertTrue(result['artifacts']['geometry'].endswith('parts.npz'))
            self.assertEqual(result['final_review']['verdict'],'pending')
            self.assertIn('TimeoutError',result['error'])

    def test_reasoner_timeout_retains_receipt_without_echoing_prompt(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);source=root/'test.png';source.write_bytes(b'test bytes')
            llm=ClaudeSceneReasoner.__new__(ClaudeSceneReasoner)
            llm.output=root;llm.model='test';llm.calls=[];llm.timeout_s=3
            llm.agentenv=SimpleNamespace(claude_command=lambda *a,**k:['test'],agent_env=lambda:{})
            with patch('scene_reasoner.subprocess.run',side_effect=subprocess.TimeoutExpired('long private prompt',3,output=b'partial')):
                with self.assertRaisesRegex(TimeoutError,'Visual model_review timed out') as error:
                    llm('model_review',[source],dict(test=True))
            self.assertNotIn('long private prompt',str(error.exception))
            self.assertEqual(llm.calls[0]['error'],'timeout')
            self.assertEqual((root/'00-model_review'/'response.txt').read_text(),'partial')


if __name__=='__main__':unittest.main()
