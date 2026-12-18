---
name: wrist-pair-dataset
description: Keep pairs of pictures from two cameras on the same wrist (a cheap colour module and a depth camera) with the arm's joints, as they come, to teach the cheap camera what the depth camera measures.
---

# Pairs of two wrist cameras, for teaching the cheap one

Operator, firstbench, 2026-12-16: compare the module camera with the D405 on tasks, and in the end distil the D405's
depth into the module camera, so that the cheap camera alone sees a lot.

## Use

    python3 api/see/wrist_pair_dataset/record.py --arm arm4 --student module2 --teacher d405

It reads only the camera broker's newest frames (`state/frames`) and the arm's state file: no camera, no arm, no
lease, nothing moves. Run it in the background and let other work move the arm. One pair per new frame of the
student; a view the arm has not left is not kept twice. Pairs go to
`state/recordings/wrist_pairs/<arm>_<student>_<teacher>/<day>/` (the hub sends that folder to the archive by
itself): `<time>.student.jpg`, `<time>.teacher.jpg`, `<time>.depth.png` (16 bit, 0.1 mm per count, 0 = none;
`record.read_depth_png` gives metres) and one line per pair in `pairs.jsonl` (both frame times, joints, hand
position and gripper before and after, `still`, the teacher's intrinsics, the valid depth fraction).

Since 2026-12-16 22:04 each pair also has the teacher's two imagers, `<time>.left.png` and `<time>.right.png`
(when the teacher publishes them: `stereo_pair` in the registry), and `teacher_stereo` in its line (focal length,
centre, baseline). `see/stereo_depth` turns them into FoundationStereo depth afterwards, which was the better
teacher on this bench (cap grasps 5/5 against 3/5 with the camera's own depth).

**Which camera does the work (operator, 2026-12-16):** for now the D405 (with FoundationStereo) is the wrist
camera to aim with; the module is not used for aiming, and this recorder keeps both for the distilling. Keep it
running through every arm4 task.

## What to know before training on it

- **Choose pairs afterwards.** Everything is kept, the moving ones too; `still` in `pairs.jsonl` says the joints
  did not change round the pair. The student publishes every 4-6 s when four modules share one USB bus, and the
  teacher frame is the newest at that moment, so a moving pair can be a second apart.
- **The teacher is wrong on clear plastic.** On firstbench's clear flasks the D405's depth looked through: 28-52 mm
  off in `see/bench_camera_accuracy`, and in `see/wrist-camera-task-compare` a clear body's patch had 43-100 %
  valid depth that put the surface 0.4-4 mm above the table. Do not use those pixels as the surface's depth
  without a separate check (two colour views of one feature gave 4.7 mm).
- **The two cameras are not at the same place.** The depth is in the teacher's picture. To supervise the student's
  pixels it has to be carried over with both cameras' poses on the flange (the D405's hand-eye and the module's fit
  are in `see/bench_camera_accuracy/results/`, neither is installed in the hub).
- First night (2026-12-16, arm4, module2 + d405): 1500 pairs by 10:06 from the task comparison's moves.

## From pairs to labels

`labels.py` carries a pair's depth into the student's upright picture through the two cameras' places on the
flange (`student_depth`), and draws it over the picture for the eye (`overlay`):

    python3 api/see/wrist_pair_dataset/labels.py <day folder> <stem> --mounts mounts_firstbench_arm4_20261216.json --out NEW_DIR

The label is sparse in the student's picture (one D405 pixel covers about 4 x 4 module pixels): train at a
quarter of the module's resolution or fill it.

**Fit the mount from the pairs first** (`labels.fit_mount(day, guess)`): features matched between the two
pictures of still pairs, each with the teacher's depth, give 3D points seen at student pixels; one pose and one
lens for all of them. Nothing is put on the table and it takes 12 s. 2026-12-16, arm4: 83 still pairs, 997
matches, 271 kept, **3.2 px fitted and 3.4 px held out** (of 1280) - where the mounts taken from the two separate
grid fits (`mounts_firstbench_arm4_20261216.json`, the guess) missed by a median 29 px. Use
`mounts_firstbench_arm4_20261216_fitted.json`. Refit when a camera has been taken off and put back.

## The first training run (2026-12-16, `run_first_20261216/`)

`train_depth.py` (docstring: model, loss, what the score means), run on the cluster with
`run_firstbench_20261216.sbatch`: 797 still pairs of the night and morning to train on, the 206 of the afternoon
session held out, 30 epochs in 51 s on one GPU. Absolute error on the held-out session, labelled pixels only:

| | median | mean | within 5 mm | within 10 mm |
|---|---:|---:|---:|---:|
| the module camera's picture through the trained model | **5.6 mm** | 12.8 mm | 46 % | 72 % |
| per-pixel median of the training labels (no picture) | 63 mm | 73 mm | 5 % | 8 % |
| one global median | 65 mm | 74 mm | 3 % | 7 % |

By range: 4.3 mm at 6-15 cm, 5.5 mm at 15-25 cm, 10.9 mm at 25-40 cm, 15.4 mm beyond. On pairs it trained on:
2.5 mm.

Read it for what it is:
- The held-out session is a later one at the same bench with the same things on the table (the lying flask of
  the task comparison is in both). It shows the model reads depth from the picture rather than from the view's
  habit; it does not show a new table or new objects.
- The score is against the depth camera, so it inherits its mistakes: on the clear flask the label is the table
  under it, and the model is taught and scored on that. In `held_out_four.jpg` (picture | label | prediction |
  error) the folded pose also shows the fingers' label lying beside the fingers in the picture: at 5-10 cm the
  D405 is at the edge of its range.
- The prediction is smooth (the head works at 1/14 of the picture and is upsampled): edges of things are blurred
  by a centimetre or more in the picture. Not yet used for any motion.

Next, in this order: more sessions and other things on the table; leave out what the depth camera cannot see
(clear plastic, the fingers) or label it another way (two colour views, the arm's own position); a head that
keeps edges; then a task tried with the module camera alone.

## What depends on this bench

Nothing in the code: the arm and the two camera names are arguments. `mounts_firstbench_arm4_20261216.json` is
this bench's arm4 (D405 hand-eye and module2 fit from `see/bench_camera_accuracy/results`): another wrist needs
its own, built with `labels.mounts_from_accuracy_results` or measured. A bench without a depth camera on a wrist
has no teacher.
