# RGB-D correspondence audit

Read-only analysis of saved observations. First reviewed on 2026-10-18.

Run with the robot Python environment (NumPy, Pillow and OpenCV):

```sh
python audit.py --run ../microscope_stack/run11_resume --output run11 --hub /path/to/wetrobo-hub --publish /path/to/hub/state/analysis/member
```

Each observation contains `frame.npz` (`rgb`, `depth`) and `report.json` (`frame_s`). This version explicitly supports the reviewed side-camera display rotation of 90 degrees clockwise; other camera layouts require changing that display mapping. Finger boxes and crop regions are run11-specific reviewed annotations, not transferable detection defaults. The depth color range and discontinuity threshold are visualization choices, not acceptance thresholds.

Outputs include full-frame and enlarged RGB/depth overlays, patch measurements, and a synthetic reproduction of mixed-generation reads using the actual hub reader with its file root temporarily replaced in this process only. No hardware access or service restart occurs. See `findings.json` for conclusions and limits. This is a diagnostic tool, not a proven grasp controller.
