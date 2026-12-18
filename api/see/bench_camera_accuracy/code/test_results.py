"""Offline regression checks for the bench ablation, using the retained numeric observation file."""

import json
import unittest
from pathlib import Path

import numpy as np
from report import summary


class TestResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parent.parent / "results"
        cls.data = json.loads((root / "measurements.json").read_text())
        cls.audit = json.loads((root / "audit.json").read_text())
        cls.fit = json.loads((root / "handeye.json").read_text())

    def test_all_attempts(self):
        samples = self.data["rows"]
        self.assertEqual(len(samples), 240)
        self.assertEqual(len({(r["method"], r["target"], r["i"]) for r in samples}), 240)
        self.assertEqual(len(summary(self.data)), 48)
        for t, x in self.data["views"].items():
            for mode in x[0]:
                self.assertEqual(len({p[mode]["stamp"] for p in x}), 5)
                self.assertEqual(len(set(self.audit[t][mode]["hashes"])), 5)

    def test_errors(self):
        for r in self.data["rows"]:
            if r["xyz"] is None:
                self.assertIsNone(r["horizontal"])
                continue
            e = np.asarray(r["xyz"]) - self.data["references"][r["target"]]["mean"]
            self.assertAlmostEqual(np.hypot(e[0], e[1]), r["horizontal"])
            self.assertAlmostEqual(abs(e[2]), r["vertical"])
            if r["method"] in "cf":
                self.assertAlmostEqual(r["vertical"], 0)

    def test_missing(self):
        cells = {(r["method"], r["target"]): r for r in summary(self.data)}
        self.assertEqual(cells["b", "clear"]["depth_fraction"], 0)
        self.assertIsNone(cells["b", "clear"]["mean_H_mm"])
        self.assertIsNone(cells["b", "mark"]["depth_fraction"])
        for t in ("B", "mark"):
            self.assertEqual(cells["h", t]["n"], 0)
        for r in self.data["rows"]:
            if r["method"] == "h" and r["xyz"] is not None:
                d = self.data["views"][r["target"]][r["i"]]["far"]
                np.testing.assert_allclose(r["xyz"], d["xyz"], atol=1e-8)

    def test_handeye(self):
        X = np.array(self.fit["T"])
        R = X[:3, :3]
        np.testing.assert_allclose(R.T @ R, np.eye(3), atol=1e-8)
        self.assertAlmostEqual(np.linalg.det(R), 1.0)
        views = self.fit["views"].values()
        self.assertEqual(len(views), 10)
        self.assertEqual(sum(len(v["uv"]) for v in views), 589)
        for name, key in [("fit_rms_px", "in_sample_px"), ("held_rms_px", "leave_pose_out_px")]:
            rms = np.sqrt(np.average([v[name] ** 2 for v in views], weights=[v["n"] for v in views]))
            self.assertAlmostEqual(rms, self.fit["summary"][key])


if __name__ == "__main__":
    unittest.main()
