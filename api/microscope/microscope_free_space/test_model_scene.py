"""Robot-free adapter regressions: pixel centres, transforms and occlusion.

Uses synthetic frames and the existing scene-volume API; never creates an Arm.
"""
import sys
import unittest
import json
import hashlib
import tempfile
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from model_scene import camera_transform, classify_fusion, depth_matrix, sample_volume,complete_parts,project_part_outline,segment_parts,inspect_and_model,project_completion,completion_view_bounds


class SceneAdapterTests(unittest.TestCase):
    def test_tool_height_includes_housing_current_opening_and_native_planned_pose(self):
        import types
        from model_scene import tool_height_description
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            (root/'scene.json').write_text(json.dumps(dict(basis_robot_to_level=np.eye(3).tolist(), level_shift=[0,0,.2])))
            (root/'completion.json').write_text(json.dumps(dict(collision_ready=False,motion_ready=False)))
            np.savez(root/'parts.npz', roof_vertices=np.array([[0,0,.4],[1,1,.5]]))
            ratio=[]
            def parts(opening):
                ratio.append(opening)
                return np.array([[0,0,.15]]),np.array([[0,0,.02],[0,.1,.02]])
            def pose(q):
                return SimpleNamespace(rotation=lambda:SimpleNamespace(as_matrix=lambda:np.eye(3)), translation=lambda:np.array([0,0,q[0]]))
            arm=SimpleNamespace(q=lambda:[.3],gripper=lambda:.7,_fk_pose=pose)
            hub=types.ModuleType('hub')
            hub.clearance=SimpleNamespace(tool_parts=parts,link6_pose=lambda a:(np.eye(3),np.array([0,0,.3])))
            with patch.dict(sys.modules,{'hub':hub}):
                result=tool_height_description(arm,completion=root/'completion.json',scene_report=root/'scene.json',parts=['roof'],plan={'stages':[{'q':[.4]}]})
            self.assertEqual(ratio,[.7])
            self.assertAlmostEqual(result['poses'][0]['parts']['roof']['underside_minus_tool_top_m'],.15)
            self.assertAlmostEqual(result['poses'][1]['parts']['roof']['underside_minus_tool_top_m'],.05)
            self.assertFalse(result['motion_gate'])
            self.assertFalse(result['collision_ready'])

    def test_selected_table_depth_hole_reuses_native_automatic_plane(self):
        from model_scene import level_frame
        from unittest.mock import Mock
        frame = SimpleNamespace(rgb=np.zeros((100,200,3)), camera='current')
        plane = {'normal':[0,0,1], 'offset_m':-.3}
        vision = SimpleNamespace(table_plane=Mock(side_effect=[
            RuntimeError('no depth at the table pixel (10,20); pick another'), plane]),
            to_robot=lambda camera, points: points)
        basis, shift, measured = level_frame(vision, frame, [.1,.2], np.array([0,0,1.]))
        np.testing.assert_allclose(shift, [0,0,.3])
        self.assertEqual(vision.table_plane.call_count, 2)
        self.assertIn('selected_pixel_retry', measured)

    def test_preview_frames_visible_object_instead_of_background_depth(self):
        vertices=np.array([[.1,.2,.3],[.12,.24,.33]])
        meshes=[('cap',vertices,[], '#ffffff'),('hidden',vertices+50,[], '#ffffff')]
        low,high=completion_view_bounds(meshes,np.array([[100.,100.,100.]]),{'hidden':False},padding_fraction=.1)
        np.testing.assert_allclose(low,[.096,.196,.296])
        np.testing.assert_allclose(high,[.124,.244,.334])

    def test_dense_projection_draws_surfaces_without_filling_apertures(self):
        from PIL import Image
        scene_root=__import__('model_scene').default_scene_root()
        sys.path.insert(0,str(scene_root))
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            x,y=np.meshgrid(np.linspace(-.4,.4,17),np.linspace(-.4,.4,17))
            vertices=np.column_stack([x.ravel(),y.ravel(),np.ones(x.size)])
            faces=[]
            for row in range(16):
                for col in range(16):
                    if 6<=row<10 and 6<=col<10:continue
                    a=row*17+col
                    faces.extend([[a,a+1,a+17],[a+1,a+18,a+17]])
            reference=np.zeros((101,101),np.uint8);reference[10:91,10:91]=255;reference[41:60,41:60]=0
            Image.fromarray(reference).save(root/'mask.png')
            frame=SimpleNamespace(rgb=np.zeros((101,101,3),np.uint8),fx=100.,fy=100.,cx=50.,cy=50.)
            report=dict(inputs={'test':dict(T_level_camera=np.eye(4))},segmentation={'test':dict(mask=str(root/'mask.png'))})
            with patch('model_scene.dependencies',return_value=(None,None,lambda *a:frame,None)):
                metrics=project_completion(root,'test',report,root,[('plate',vertices,np.array(faces),'#cc2222')],root,scene_root)
            rendered=np.array(Image.open(root/'projection-test.jpg'))
            self.assertGreater(metrics['projected_pixels'],5000)
            self.assertGreater(metrics['iou'],.95)
            self.assertLess(rendered[50,50].max(),10,'Projection filled an observed aperture')
            self.assertGreater(rendered[20,20].max(),40,'Dense mesh was not drawn')

    def test_reviewed_aperture_exclusion_preserves_original_sam(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            frame=SimpleNamespace(rgb=np.zeros((11,11,3),np.uint8),unix_s=123.)
            segment=SimpleNamespace(segment=lambda *a,**k:dict(masks=[np.ones((11,11),bool)],scores=[.99],model='test'))
            part=dict(name='plate',box=[0,0,1,1],points=[[.1,.1]],labels=[1],color='#112233',
                reviewed_exclusions=[dict(polygon=[[.4,.4],[.6,.4],[.6,.6],[.4,.6]],review='synthetic hole')])
            result=segment_parts(root,dict(camera='test',parts=[part]),root,None,segment,lambda *a:frame)
            self.assertEqual(np.array(Image.open(root/'plate-mask.png'))[5,5],0)
            self.assertEqual(np.array(Image.open(root/'plate-sam.png'))[5,5],255)
            self.assertIn('reviewed_exclusions',result['plate']['selection'])

    def test_composed_crop_preserves_source_and_returns_model_verdict(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);source=root/'source.png'
            pixels=np.arange(48,dtype=np.uint8).reshape(4,4,3)
            Image.fromarray(pixels).save(source);before=source.read_bytes()
            args=SimpleNamespace(output=root,phase='complete')
            verdict=dict(display_ready=True,motion_ready=False)
            with patch('model_scene.run_phase',return_value=verdict):
                result=inspect_and_model(args,[dict(image=source,box=[1,1,3,3],output=root/'crop.png',scale=1)])
            np.testing.assert_array_equal(np.array(Image.open(root/'crop.png')),pixels[1:3,1:3])
            self.assertEqual(source.read_bytes(),before)
            self.assertEqual(result['model'],verdict)
            self.assertTrue((root/'review_and_model.json').exists())

    def run_synthetic_completion(self, empty=False,kind='observed_mesh',role=None):
        """A tilted plate with an aperture must remain open after regularization."""
        from PIL import Image
        scene_root=__import__('model_scene').default_scene_root()
        sys.path.insert(0,str(scene_root))
        with tempfile.TemporaryDirectory() as root:
            root=Path(root);source=root/'source';masks=root/'masks';output=root/'output'
            source.mkdir();masks.mkdir()
            x,y=np.meshgrid(np.linspace(-.12,.12,9),np.linspace(-.12,.12,9))
            points=np.column_stack([x.ravel(),y.ravel(),(.2+.02*x).ravel()])
            mask=np.ones((9,9),bool);mask[3:6,3:6]=False
            if empty:mask[:]=False
            faces=[]
            for row in range(8):
                for col in range(8):
                    a=row*9+col
                    faces.extend([[a,a+1,a+9],[a+1,a+10,a+9]])
            np.savez(source/'organized.npz',vertices_xyz_m=points,faces=faces,valid_vertex_mask=np.ones(81,bool))
            np.savez(source/'space.npz',origin=np.zeros(3),shape_xyz=[3,3,3],voxel_m=.01,
                     free=np.zeros((3,3,3),bool),unknown=np.ones((3,3,3),bool))
            Image.fromarray(np.uint8(mask)*255).save(masks/'stage-mask.png')
            (masks/'segmentation.json').write_text(json.dumps({'stage':{'score':.3}}))
            (source/'report.json').write_text(json.dumps({'capture':'synthetic',
                'segmentation':{'synthetic':{'mask':str(masks/'stage-mask.png')}}}))
            (source/'profile.json').write_text(json.dumps({'camera_id':'synthetic','organized_shape_hw':[9,9]}))
            spec=dict(camera='synthetic',priors=dict(quantiles=[.03,.97],fit={}),parts=[dict(
                name='stage',label='Stage',role=role or ('horizontal_surface' if kind=='observed_mesh' else 'table_supported'),kind=kind,
                color='#333333',thickness_hypothesis_m=.008)])
            before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in source.iterdir()}
            with patch('model_scene.dependencies'),patch('model_scene.render_completion'),patch('model_scene.project_completion',return_value={}):
                result=complete_parts(source,spec,masks,output,root,root,scene_root)
            after={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in source.iterdir()}
            self.assertEqual(before,after)
            saved=np.load(output/'parts.npz')
            return result,{k:saved[k] for k in saved.files}

    def test_box_surface_supplies_measured_plane_for_outline(self):
        result,_=self.run_synthetic_completion(kind='box',role='horizontal_surface')
        part=result['parts'][0]
        self.assertAlmostEqual(part['plane_height_m'],.2)
        self.assertIn('absolute_height_residual_p90_m',part)
        self.assertFalse(result['motion_ready'])

    def test_cylinder_completion_is_not_silently_a_box(self):
        result,mesh=self.run_synthetic_completion(kind='cylinder')
        self.assertEqual(result['parts'][0]['geometry']['kind'],'cylinder')
        size=result['parts'][0]['geometry']['size_xyz_m']
        self.assertAlmostEqual(size[0],size[1])
        self.assertGreater(len(mesh['stage_faces']),12)
        self.assertFalse(result['parts'][0]['fit']['free_space_optimized'])

    def test_rgb_outline_allows_unknown_thickness(self):
        scene_root=__import__('model_scene').default_scene_root()
        sys.path.insert(0,str(scene_root))
        from rollout import scene_volume
        frame=SimpleNamespace(fx=100.,fy=100.,cx=4.,cy=4.,unix_s=1.)
        vision=SimpleNamespace(to_robot=lambda c,p:p,
            ray_to_plane=lambda frame,plane,u,v:[(u-4)*.01,(v-4)*.01,1.])
        report=dict(basis_robot_to_level=np.eye(3),level_shift=np.zeros(3),inputs={})
        with patch('model_scene.dependencies',return_value=(vision,None,lambda *a:frame,scene_volume)):
            vertices,faces,receipt=project_part_outline(dict(camera='test',pixel_stride=1,thickness_hypothesis_m=0.),
                np.ones((9,9),bool),1.,report,Path('.'),Path('.'),scene_root)
        self.assertTrue(np.allclose(vertices[:,2],1.))
        self.assertGreater(len(faces),0)

    def test_structural_completion_retains_hole_and_low_confidence(self):
        result,mesh=self.run_synthetic_completion()
        self.assertEqual(result['low_confidence_parts'],['stage'])
        self.assertFalse(result['motion_ready'])
        vertices=mesh['stage_vertices'];faces=mesh['stage_faces']
        for tri in vertices[faces][:,:,:2]:
            a,b,c=tri
            matrix=np.column_stack([b-a,c-a])
            if abs(np.linalg.det(matrix))<1e-10:continue
            u,v=np.linalg.solve(matrix,-a)
            self.assertFalse(u>=0 and v>=0 and u+v<=1,'Aperture centre became covered')

    def test_no_observation_does_not_create_a_part(self):
        result,mesh=self.run_synthetic_completion(empty=True)
        self.assertEqual(result['parts'][0]['status'],'unobserved')
        self.assertFalse(mesh)

    def test_rgb_outline_projection_does_not_require_camera_depth(self):
        scene_root=__import__('model_scene').default_scene_root()
        sys.path.insert(0,str(scene_root))
        from rollout import scene_volume
        # No depth attribute exists: the projection must use RGB rays only.
        frame=SimpleNamespace(fx=100.,fy=100.,cx=4.,cy=4.,unix_s=1.)
        vision=SimpleNamespace(to_robot=lambda c,p:p,
            ray_to_plane=lambda frame,plane,u,v:[(u-4)*.01,(v-4)*.01,1.])
        deps=(vision,None,lambda *args:frame,scene_volume)
        spec=dict(camera='synthetic',pixel_stride=1,thickness_hypothesis_m=.008,
            landmark_alignment=dict(reference_camera='reference',source_pixels_uv=[[1,1],[7,1]],
                                    reference_pixels_uv=[[1,1],[7,1]]))
        mask=np.ones((9,9),bool);mask[3:6,3:6]=False
        report=dict(basis_robot_to_level=np.eye(3),level_shift=np.zeros(3),
                    inputs=dict(reference=dict(T_level_camera=np.eye(4))))
        with patch('model_scene.dependencies',return_value=deps):
            vertices,faces,receipt=project_part_outline(spec,mask,1.,report,Path('.'),Path('.'),scene_root)
        self.assertFalse(receipt['camera_depth_used'])
        self.assertGreater(len(faces),0)
        self.assertTrue(np.isfinite(vertices).all())
        self.assertAlmostEqual(float(vertices[:,2].max()),1.)
        self.assertLess(receipt['landmark_alignment']['after_fit_residual_m'],1e-8)
    def test_noninteger_rgb_depth_scale_preserves_rays(self):
        frame=SimpleNamespace(fx=726.1,fy=726.1,cx=355.35,cy=469.89,
                              scale_x=3.75,scale_y=3.75)
        matrix=depth_matrix(frame)
        cols=np.array([0,17,191.]);rows=np.array([0,91,255.])
        expected=np.stack([((cols+.5)*frame.scale_x-.5-frame.cx)/frame.fx,
                           ((rows+.5)*frame.scale_y-.5-frame.cy)/frame.fy],axis=1)
        actual=np.stack([(cols-matrix[0,2])/matrix[0,0],
                         (rows-matrix[1,2])/matrix[1,1]],axis=1)
        np.testing.assert_allclose(actual,expected,atol=1e-14)

    def test_accepted_transform_is_not_applied_twice(self):
        rotation=np.array([[0,-1,0],[1,0,0],[0,0,1.]])
        translation=np.array([.4,.2,1.1])
        vision=SimpleNamespace(to_robot=lambda camera,p:p@rotation.T+translation)
        basis=np.array([[1,0,0],[0,0,-1],[0,1,0.]])
        shift=np.array([0,0,.6])
        r,t=camera_transform(vision,'synthetic',basis,shift)
        p=np.array([[.2,.3,.7],[-.5,.4,.9]])
        np.testing.assert_allclose(p@r.T+t,(p@rotation.T+translation)@basis.T-shift)

    def test_conflict_and_unseen_are_never_free(self):
        free,occupied,conflict,unknown=classify_fusion(
            np.array([0,1,0,1]),np.array([0,0,1,1]))
        np.testing.assert_array_equal(free,[False,True,False,False])
        np.testing.assert_array_equal(occupied,[False,False,True,False])
        np.testing.assert_array_equal(conflict,[False,False,False,True])
        np.testing.assert_array_equal(unknown,[True,False,False,False])

    def test_scene_volume_preserves_occluded_unknown(self):
        # Canonical reconstruction module, discovered from installed skill.
        skill=(Path.home()/'.codex/skills/reconstruct-3d-scene').resolve()
        sys.path.insert(0,str(skill.parents[1]))
        from rollout.scene_volume import VoxelGrid,integrate_projective_depth
        depth=np.ones((9,9));matrix=np.array([[10,0,4],[0,10,4],[0,0,1.]])
        grid=VoxelGrid(np.array([-.025,-.025,.5]),.05,(15,1,1))
        volume=integrate_projective_depth(depth,matrix,grid,truncation_m=.05)
        free,occupied=sample_volume(volume,np.array([[0,0,.6],[0,0,1.025],[0,0,1.2]]))
        np.testing.assert_array_equal(free,[True,False,False])
        np.testing.assert_array_equal(occupied,[False,True,False])
        self.assertTrue(volume.unknown[-1,0,0])


if __name__=='__main__':unittest.main()
