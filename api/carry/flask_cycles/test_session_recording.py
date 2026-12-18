"""Synthetic evidence-integrity and encoder tests; never connect to a camera."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from PIL import Image
from record_session import load_rows, encode
from session_highlights import ledger_rows, make_plan, changed_interval, split_coverage, render


class SessionRecordingTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.root=Path(self.folder.name)
        self.rows=[]
        for number,stamp in enumerate((100.,100.8,102.)):
            path=self.root/f'frame-{number:07}.jpg'
            Image.new('RGB',(160,120),(number*70,40,100)).save(path)
            self.rows.append({'frame_unix_s':stamp,'received_unix_s':stamp+.1,
                'file':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
        self.ledger=self.root/'frames.jsonl'
        self.ledger.write_text(''.join(json.dumps(row)+'\n' for row in self.rows))

    def tearDown(self):
        self.folder.cleanup()

    def test_recover_interrupted_final_append_but_reject_complete_corruption(self):
        saved=self.ledger.read_text()
        self.ledger.write_text(saved+'{"frame_')
        self.assertEqual(len(load_rows(self.root)),3)
        self.assertEqual(len(ledger_rows(self.root)),3)
        self.ledger.write_text(saved+'{"frame_\n')
        with self.assertRaises(ValueError): load_rows(self.root)
        with self.assertRaises(ValueError): ledger_rows(self.root)

    def test_mutated_saved_frame_refuses_finalization(self):
        (self.root/self.rows[1]['file']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):
            load_rows(self.root)

    def test_highlights_include_direct_recovery_without_action_receipt(self):
        (self.root/'actions').mkdir()
        (self.root/'session.json').write_text(json.dumps({'status':'recording'}))
        direct=self.root/'return_reviewed_final_lift'/'execute'
        direct.mkdir(parents=True)
        (direct/'report.json').write_text(json.dumps({'dispatch_attempted':True,
            'image_before':{'frame_unix_s':100.3},'image_after':{'frame_unix_s':101.9}}))
        descent=self.root/'return_descent';descent.mkdir()
        (descent/'report.json').write_text(json.dumps({'dispatch_attempted':True,'execute_requested':True,
            'image_before':{'frame_unix_s':100.1},'image_after':{'frame_unix_s':100.5}}))
        plan=make_plan(self.root,self.root)
        self.assertEqual(len(plan['events']),2)
        self.assertTrue(all('direct_report_sha256' in e for e in plan['events']))
        self.assertEqual(plan['events'][1]['title'],'Lift after the geometric review')

    def test_two_sessions_replace_unrecorded_motion_with_labeled_stills(self):
        (self.root/'session.json').write_text(json.dumps({'status':'published','end_reason':'signal_15'}))
        part2=self.root/'part2';part2.mkdir()
        (part2/'session.json').write_text(json.dumps({'status':'recording'}))
        later=[]
        for row in self.rows:
            shutil.copyfile(self.root/row['file'],part2/row['file'])
            later.append({**row,'frame_unix_s':row['frame_unix_s']+20})
        (part2/'frames.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in later))
        direct=self.root/'extra_clearance_lift'/'execute';direct.mkdir(parents=True)
        (direct/'report.json').write_text(json.dumps({'dispatch_attempted':True,
            'image_before':{'frame_unix_s':108.,'local':str(self.root/self.rows[0]['file'])},
            'image_after':{'frame_unix_s':112.,'local':str(self.root/self.rows[1]['file'])}}))
        plan=make_plan(self.root,[self.root,part2])
        self.assertEqual(plan['video_coverage_intervals'],[[100.,102.],[120.,122.]])
        self.assertEqual([e['kind'] for e in plan['events']],['still','still'])
        self.assertEqual([e['source_frame_unix_s'] for e in plan['events']],[108.,112.])
        self.assertTrue(all('not recorded' in e['note'] for e in plan['events']))
        self.assertTrue(any('SIGTERM' in x for x in plan['limitations']))
        self.assertEqual(plan['recording_status_at_plan'],'recording')

    def test_partial_gap_splits_clips_and_cannot_be_trimmed_away(self):
        event={'kind':'clip','source_start_s':100.,'source_end_s':122.,'title':'Actual lift','note':'1x'}
        coverage=[[100.,102.],[120.,122.]]
        pieces=split_coverage([event],coverage)
        self.assertEqual([e['kind'] for e in pieces],['clip','gap_card','clip'])
        self.assertEqual((pieces[1]['missing_video_start_s'],pieces[1]['missing_video_end_s']),(102.,120.))
        start,end,edit=changed_interval(self.root,self.rows,100.,122.,coverage)
        self.assertEqual((start,end),(100.,122.))
        self.assertIn('gap',edit['method'])

    def test_failed_action_retains_executed_primitive_interval(self):
        (self.root/'session.json').write_text(json.dumps({'status':'recording'}))
        action=self.root/'actions'/'place';action.mkdir(parents=True)
        report={'dispatch_attempted':True,'operations':[{'dispatch_attempted':True}],
                'error_report':{'dispatch_attempted':False},'error':'Later segment preflight refused'}
        (action/'receipt.json').write_text(json.dumps({'phase':'place','action_id':'place',
            'started_unix_s':100.1,'finished_unix_s':101.9,'status':'primitive_failed',
            'primitive_reports':[{'path':str(action/'report.json'),'report':report}]}))
        event=make_plan(self.root,self.root)['events'][0]
        self.assertIn('executed',event['title'])
        self.assertIn('not established',event['note'])
        self.assertNotIn('last four',event['edit']['method'])

    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg needed')
    def test_render_multiple_sessions_with_same_frame_filenames_and_explicit_gap(self):
        (self.root/'session.json').write_text(json.dumps({'status':'published'}))
        part2=self.root/'part2';part2.mkdir()
        (part2/'session.json').write_text(json.dumps({'status':'published'}))
        later=[]
        for row in self.rows:
            path=part2/row['file'];Image.new('RGB',(160,120),'green').save(path)
            later.append({**row,'frame_unix_s':row['frame_unix_s']+20,
                          'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
        (part2/'frames.jsonl').write_text(''.join(json.dumps(row)+'\n' for row in later))
        events=split_coverage([{'kind':'clip','source_start_s':101.,'source_end_s':121.,
            'title':'Recorded action','note':'Actual frames'}],[[100.,102.],[120.,122.]])
        config=self.root/'config.json';config.write_text(json.dumps({'session':str(self.root),
            'sessions':[str(self.root),str(part2)],'events':events}))
        render(config,self.root/'rendered')
        manifest=json.loads((self.root/'rendered'/'manifest.json').read_text())
        self.assertEqual(manifest['duration_s'],5.)
        self.assertEqual(manifest['chapters'][1]['kind'],'gap_card')
        sources=[frame['session'] for chapter in manifest['chapters'] for frame in chapter.get('source_frames',[])]
        self.assertEqual(set(sources),{str(self.root),str(part2)})

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'ffmpeg needed')
    def test_encoding_preserves_gap_duration_and_phone_format(self):
        result=encode(self.root,load_rows(self.root),102.2)
        self.assertAlmostEqual(result['source_duration_s'],2.2)
        info=json.loads(subprocess.check_output(['ffprobe','-v','error',
            '-show_entries','stream=codec_name,pix_fmt:format=duration','-of','json',
            str(self.root/'session.mp4')]))
        self.assertEqual(info['streams'][0]['codec_name'],'h264')
        self.assertEqual(info['streams'][0]['pix_fmt'],'yuv420p')
        self.assertAlmostEqual(float(info['format']['duration']),2.2,delta=.21)
        movie=(self.root/'session.mp4').read_bytes()
        self.assertLess(movie.index(b'moov'),movie.index(b'mdat'))


if __name__=='__main__':
    unittest.main()
