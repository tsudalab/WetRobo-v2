"""Offline accounting tests for actual-artifact summary; synthetic files only."""
import json
from pathlib import Path
import tempfile
import unittest

from summarize_live import classify, dispatch_status, phase_of, refusal_detail, summarize


class SummaryTests(unittest.TestCase):
    def test_direct_reviewed_lift_identified_without_dispatcher_metadata(self):
        self.assertEqual(phase_of({'kind': 'reviewed_exact_pixel_lift'}, {}), 'lift')

    def test_native_preflight_refusal_outranks_wrapper_call_intent(self):
        report = {'dispatch_attempted': True, 'error': 'Descent sweep refused',
                  'error_report': {'dispatch_attempted': False}}
        dispatched, source = dispatch_status(report)
        self.assertFalse(dispatched)
        self.assertEqual(source, 'native_operation_or_error_report')
        self.assertEqual(classify(report, dispatched), 'preflight_rejected_no_actuator_dispatch')

    def test_contact_candidate_is_not_guard_fault(self):
        report = {'dispatch_attempted': True, 'operation': {'status': 'contact_candidate',
                  'dispatch_attempted': True}}
        self.assertEqual(classify(report, dispatch_status(report)[0]), 'primitive_completed')
        self.assertEqual(classify({'error': 'Torque guard tripped'}, True), 'physical_guard_error_reported')
        self.assertEqual(classify({'error': 'Observation did not settle'}, True),
                         'post_dispatch_error_not_classified_as_guard')

    def test_scene_age_fault_without_dispatch_is_freshness_not_physical_guard(self):
        report = {'dispatch_attempted': True,
                  'error': 'ContactSeekRefused: Contact-search scene exceeded 30 second dispatch age',
                  'error_report': {'status': 'fault', 'dispatch_attempted': False}}
        dispatched = dispatch_status(report)[0]
        self.assertFalse(dispatched)
        self.assertEqual(classify(report, dispatched), 'preflight_rejected_no_actuator_dispatch')
        self.assertEqual(refusal_detail(report, dispatched)['kind'], 'scene_freshness_preflight_refusal')
        self.assertIsNone(refusal_detail(report, dispatched)['measured_at_stop'])
        # A refusal of a later stage must not erase movement already completed.
        report['operations'] = [{'dispatch_attempted': True, 'status': 'contact_not_detected'}]
        dispatched = dispatch_status(report)[0]
        self.assertTrue(dispatched)
        self.assertEqual(classify(report, dispatched), 'post_dispatch_error_not_classified_as_guard')

    def test_direct_reports_included_copied_receipts_deduplicated(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            direct = root / 'return_descent' / 'report.json'; direct.parent.mkdir()
            native = {'before': {'arm': 'fixture'}, 'after': {}, 'dispatch_attempted': True,
                      'execute_requested': True, 'operation': {'dispatch_attempted': True},
                      'image_before': {'frame_unix_s': 10}, 'image_after': {'frame_unix_s': 12}}
            direct.write_text(json.dumps(native))
            copied = root / 'copy' / 'report.json'; copied.parent.mkdir(); copied.write_bytes(direct.read_bytes())
            receipt = {'phase': 'descend', 'action_id': 'fixture', 'started_unix_s': 9,
                       'finished_unix_s': 13, 'primitive_reports': [{'path': str(direct)}]}
            (root / 'receipt.json').write_text(json.dumps(receipt))
            (root / 'resume_receipt.json').write_text(json.dumps(receipt))
            result = summarize(root)
            self.assertEqual(result['counts']['unique_native_reports'], 1)
            self.assertIsNone(result['success_rate'])
            self.assertFalse(result['full_cycle_certified'])
            self.assertEqual(result['known_subprocess_elapsed_sum_s'], 4)
            self.assertEqual(len(result['actions'][0]['receipt_sources']), 2)
            self.assertIn(str(direct), [result['actions'][0]['source']]+result['actions'][0]['aliases'])

    def test_finalized_session_outranks_stale_recording_heartbeat(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);video=root/'continuous_video';video.mkdir()
            (video/'session.json').write_text(json.dumps({'status':'published','started_unix_s':10}))
            (video/'status.json').write_text(json.dumps({'status':'recording','frame_count':12,
                'latest_frame':{'frame_unix_s':20}}))
            result=summarize(root)
            self.assertFalse(result['provisional'])
            self.assertEqual(result['continuous_session']['status'],'published')
            self.assertFalse(result['full_cycle_certified'])

    def test_new_session_keeps_summary_provisional_and_records_gap(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            for name,state,start,last in [('continuous_video','published',10,20),
                                           ('continuous_video_part2','recording',30,40)]:
                folder=root/name;folder.mkdir()
                (folder/'session.json').write_text(json.dumps({'status':state,'started_unix_s':start}))
                (folder/'status.json').write_text(json.dumps({'status':'recording',
                    'latest_frame':{'frame_unix_s':last}}))
            result=summarize(root)
            self.assertTrue(result['provisional'])
            self.assertEqual(len(result['recording_sessions']),2)
            self.assertEqual(result['recording_gaps'][0]['duration_s'],10)
            self.assertFalse(result['full_task_continuously_recorded'])


if __name__ == '__main__':
    unittest.main()
