"""Knowledge retrieval and contact decisions; no device or network access."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from api_client import Arm
from grasp_review import evaluate
from knowhow import retrieve


class KnowledgeTests(unittest.TestCase):
    def test_japanese_task_selects_contact_and_leveling(self):
        result = retrieve("フラスコ 横置き 掴む", audit_path=None)
        ids = [c["id"] for c in result["lessons"]]
        self.assertEqual(ids[0], "per_finger")
        self.assertIn("level_flask", ids)
        self.assertTrue(all(c["adaptation_current"] for c in result["lessons"]))

    def test_empty_recovery_is_compact_and_logged_as_retrieval_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log.jsonl"
            result = retrieve("empty recovery per_finger contact", limit=2, audit_path=path)
            self.assertIn("empty_recovery", [c["id"] for c in result["lessons"]])
            self.assertEqual(json.loads(path.read_text())["event"], "retrieved")
            self.assertEqual(len(result["lessons"]), 2)

    def test_missing_source_never_claims_current_adaptation(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = retrieve("フラスコ", workspace=tmp, audit_path=None)
            self.assertTrue(result["lessons"])
            self.assertFalse(any(c["adaptation_current"] for c in result["lessons"]))


class GraspReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        image = Path(self.tmp.name) / "frame.jpg"
        image.write_bytes(b"immutable camera fixture")
        self.now = time.time()
        self.position = {n: 0. for n in ("shoulder_pan", "shoulder_lift", "elbow_flex",
                                        "wrist_flex", "wrist_roll", "gripper")}
        self.state = {"position": self.position.copy(), "stopped": False, "active_job": None}
        self.view = {"images": {"wrist": {"path": str(image), "received_unix_s": self.now}},
                     "image_sha256": {"wrist": hashlib.sha256(image.read_bytes()).hexdigest()},
                     "state": {"position": self.position.copy()}, "overview": "fixture.jpg"}
        self.judgment = {
            "fingers": {n: {"placement": "beside_target", "evidence": n + " visible beside cap"}
                        for n in ("left", "right")},
            "target_in_gap": True, "opposing_sides": True, "target_moved": False,
            "bounded_trial_justified": True, "depth_limitations": "Single-view depth remains uncertain",
        }
        self.arm = Arm()
        self.arm.state = Mock(return_value=self.state)
        self.arm.grasp_lift = Mock(return_value={"status": "completed", "object_lift_verified": False})
        self.arm.knowhow = Mock(return_value={})

    def result(self):
        return evaluate(self.view, self.judgment, self.state, now_s=self.now)

    def test_bilateral_review_is_only_a_candidate(self):
        result = self.result()
        self.assertTrue(result["closure_candidate"])
        self.assertFalse(result["grasp_confirmed"])

    def test_one_sided_contact_never_dispatches_close(self):
        self.judgment["fingers"]["right"]["placement"] = "on_top_or_rim"
        result = self.arm.grasp_reviewed(self.view, self.judgment, idempotency_key="fixture")
        self.assertFalse(result["dispatched"])
        self.assertEqual(result["contact_review"]["recovery"], "lift_clear_then_relocalize")
        self.arm.grasp_lift.assert_not_called()

    def test_stale_replaced_and_changed_pose_rejected(self):
        original = copy.deepcopy(self.view)
        self.view["images"]["wrist"]["received_unix_s"] -= 121
        self.assertFalse(self.result()["closure_candidate"])
        self.view = copy.deepcopy(original)
        self.view["image_sha256"]["wrist"] = "wrong"
        self.assertFalse(self.result()["closure_candidate"])
        self.view = original
        self.state["position"]["wrist_roll"] = 2
        self.assertFalse(self.result()["closure_candidate"])

    def test_hidden_finger_displaced_target_and_missing_depth_review_rejected(self):
        original = copy.deepcopy(self.judgment)
        for mutation in ("hidden", "moved", "depth"):
            self.judgment = copy.deepcopy(original)
            if mutation == "hidden":
                self.judgment["fingers"]["left"]["placement"] = "occluded"
            elif mutation == "moved":
                self.judgment["target_moved"] = True
            else:
                self.judgment["depth_limitations"] = ""
            self.assertFalse(self.result()["closure_candidate"], mutation)

    def test_reviewed_close_calls_existing_contact_gated_phase_once(self):
        result = self.arm.grasp_reviewed(self.view, self.judgment, idempotency_key="fixture", lift_m=.015)
        self.arm.grasp_lift.assert_called_once_with(idempotency_key="fixture", lift_m=.015)
        self.assertTrue(result["dispatched"])
        self.assertFalse(result["object_lift_verified"])

    def test_preclose_movement_cannot_reuse_review(self):
        with self.assertRaises(ValueError):
            self.arm.grasp_reviewed(self.view, self.judgment, idempotency_key="fixture",
                                    alignment=[{"op": "move_by", "dx": .02}])
        self.arm.grasp_lift.assert_not_called()

    def test_no_automatic_stop_clear(self):
        self.state["stopped"] = True
        self.assertFalse(self.result()["closure_candidate"])

    def test_opening_without_contact_has_no_empty_grasp_advice(self):
        arm = Arm()
        arm.run = Mock(return_value={"id": "fixture", "status": "completed", "results": [
            {"op": "grip", "elapsed_s": 1, "result": {"contact_candidate": False}},
            {"op": "observe", "elapsed_s": 0, "result": {"overview": "x", "state": {}}},
        ]})
        arm.knowhow = Mock()
        arm.phase([{"op": "grip", "percent": 28}], idempotency_key="open")
        arm.knowhow.assert_not_called()


if __name__ == "__main__":
    unittest.main()
