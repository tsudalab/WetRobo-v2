# Rejected-path video evidence

Use after every geometric path rejection, as explicitly requested by labowner.
This is a reporting skill, not a robot manipulation policy. Never acquire an arm,
reset it, or command motion just to generate the visualization.

## Fast start in a new place

1. Read the site's current arm/tool/frame/camera facts and accepted calibration.
2. Use the common `hub.clearance.check_path`; the deployed observability hook
   saves rejected geometry and returns `refusal_evidence` with video and GIF URLs.
3. Review the evidence on the member's analysis page and share its direct link.
4. Say whether this was a pre-motion geometric rejection, an actual torque stop,
   or an exception before a geometric result was available. This renderer depicts
   a fixed-orientation geometric sweep, not a physics or joint-path simulation.
5. If artifact generation failed, the rejection remains authoritative. Report
   `refusal_evidence_error`, repair the reporting failure, and render the saved
   geometry if available. Do not dispatch the refused move.

Observed reconstruction generation took roughly 6 seconds after initialization;
actual time depends on image size and compression. Cold detection/service startup
can be substantially longer. No grasp or robot replay is certified here.

## What is saved

The failed segment's exact obstacle cloud and model offsets, source image and
intrinsics, the camera transform used on that cloud, initial flange position,
waypoints, per-sample closest tool/obstacle points and clearances, exclusions,
margin, verdict, timestamp, JSON and compressed arrays, still, GIF and MP4.
The animation displays only through the rejected segment, not unchecked later
segments. MP4 encoding failure retains the GIF fallback. Rendering failure never
changes rejection into acceptance. Phone HTTP byte-range playback is supported.

The native MCP server may retain an already-imported module until reconnection;
new Python processes load the hook immediately. For an old MCP result with no
video, generate from recorded evidence and label any missing inputs. Persistent
workspace instructions require sharing an artifact even for that older path.

## What depends on this bench

The initial `reconstruct.py` is a retrospective example for one recorded failed
lift; it explicitly lacks the original cloud and uses the installed model plus
an adjacent archived image. Do not use that example as fresh planning evidence.
The renderer currently requires the installed Noto CJK font, Pillow and NumPy;
MP4 additionally uses ffmpeg/libx264. Site data and output paths are supplied by
the caller. The monitor address is read from the hub registry.

## Verification and deployment

`python system/path_refusal_video/test_integration.py` checks that rendering
failure preserves rejection, exact rejected data reaches the renderer, video
cards replace duplicate stills, and byte-range HTTP requests work.
`hub.patch` is the deployed common-hub change; `refusal_video.py` is its source.
`verify_live.py` does a read-only live check, never a motion. A missing SAM service
is an input error, not a successful rejection visualization or a physical fault.
