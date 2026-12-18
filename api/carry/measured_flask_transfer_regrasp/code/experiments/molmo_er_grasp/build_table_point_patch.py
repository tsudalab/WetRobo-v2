"""Prepare, never install, an optional public clearance table-point patch.

Last checked 2026-10-12. Reads shared hub/clearance.py and writes a proposed copy
and unified patch in this workspace. Existing 6 mm support removal and default
20 mm margins are untouched. None preserves prior behavior and call signatures.
"""
import argparse
import difflib
import hashlib
import json
from pathlib import Path


def propose(source):
    replacements=[
        ('allow_table_contact: bool = False) -> dict:',
         'allow_table_contact: bool = False, table_point: tuple[float, float] | None = None) -> dict:',2),
        ('    valid = vision.valid_depth(frame.depth)\n', '''    table_pixel = None
    if table_point is not None:
        point = np.asarray(table_point, dtype=float)
        if point.shape != (2,) or not np.isfinite(point).all() or np.any(point < 0) or np.any(point > 1):
            raise ValueError('table_point must be two finite raw-analysis fractions in [0, 1]')
        if not allow_table_contact:
            raise ValueError('table_point requires explicit allow_table_contact=True')
        if not 0 <= frame.age_s < 2:
            raise RuntimeError('Fresh obstacle frame required for explicit table_point')
        h, w = frame.rgb.shape[:2]
        table_pixel = tuple((point * [w - 1, h - 1]).tolist())
    valid = vision.valid_depth(frame.depth)
''',1),
        ('        support = vision.table_plane(frame)\n',
         '        support = vision.table_plane(frame) if table_pixel is None else vision.table_plane(frame, table_pixel=table_pixel)\n',1),
        ('    removed = np.zeros_like(valid)\n', '''    if support is not None and table_point is not None:
        support = {**support, 'selected_by_raw_table_point': point.tolist(),
                   'selected_table_pixel': list(table_pixel)}
    removed = np.zeros_like(valid)
''',1),
        ('    base = obstacles(arm, camera, ignore, frame=frame, opening_ratio=ratio,\n                     allow_table_contact=allow_table_contact)\n',
         '    table_options = {} if table_point is None else {"table_point": table_point}\n    base = obstacles(arm, camera, ignore, frame=frame, opening_ratio=ratio,\n                     allow_table_contact=allow_table_contact, **table_options)\n',1),
        ('frame=frame, opening_ratio=ratio, allow_table_contact=allow_table_contact) \\\n',
         'frame=frame, opening_ratio=ratio, allow_table_contact=allow_table_contact, **table_options) \\\n',1),
        ('    """Everything the camera\'s depth sees, in robot coordinates, minus the arm itself."""',
         '''    """Depth obstacles minus the arm and explicitly permitted support contact.

    Optional table_point is a fresh, visible point on the support surface, as
    (u, v) fractions in [0,1] of the full unrotated raw analysis image. It selects
    the measured plane, not a remembered plane or an exclusion region. None
    retains automatic plane choice. Explicit points require a frame under 2 s.
    """''',1),
        ('    must reach. Returns ok=False with the first segment that comes closer than margin.\n',
         '    must reach. Returns ok=False with the first segment that comes closer than margin.\n    Optional table_point uses raw-analysis normalized fractions and selects the\n    support plane for both clouds from this call\'s single captured frame.\n',1)
    ]
    changed=source
    for old,new,count in replacements:
        if changed.count(old)!=count:
            raise ValueError(f'Shared source changed: expected {count} occurrences of {old!r}')
        changed=changed.replace(old,new)
    # Check capture freshness once at the public check_path entry, not again
    # after the first cloud's SAM processing. The private core cannot be reached
    # through a public API option that disables freshness checks.
    wrapper = '''def obstacles(arm, camera: str = "side", ignore: list[str] | None = None,
              *, frame=None, opening_ratio: float | None = None,
              allow_table_contact: bool = False, table_point: tuple[float, float] | None = None) -> dict:
    """Depth obstacles; optional table_point is fresh raw-image fractions [0,1]."""
    return _obstacles(arm, camera, ignore, frame=frame, opening_ratio=opening_ratio,
                      allow_table_contact=allow_table_contact, table_point=table_point)


'''
    changed = changed.replace('def obstacles(arm,', 'def _obstacles(arm,', 1)
    start = changed.index('def _obstacles(')
    changed = changed[:start]+wrapper+changed[start:]
    start = changed.index('def _obstacles(')
    changed = changed[:start]+changed[start:].replace('table_point: tuple[float, float] | None = None) -> dict:',
        'table_point: tuple[float, float] | None = None, _frame_validated: bool = False) -> dict:', 1)
    changed = changed.replace('if not 0 <= frame.age_s < 2:', 'if not _frame_validated and not 0 <= frame.age_s < 2:', 1)
    changed = changed.replace('    table_options = {} if table_point is None else {"table_point": table_point}\n', '''    table_options = {} if table_point is None else {"table_point": table_point}
    obstacle_builder = obstacles
    if table_point is not None:
        if not 0 <= frame.age_s < 2:
            raise RuntimeError('Fresh obstacle frame required for explicit table_point')
        from functools import partial
        obstacle_builder = partial(_obstacles, _frame_validated=True)
''', 1)
    changed = changed.replace('    base = obstacles(arm,', '    base = obstacle_builder(arm,', 1)
    changed = changed.replace('    final = obstacles(arm,', '    final = obstacle_builder(arm,', 1)
    compile(changed,'proposed_clearance.py','exec')
    return changed


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output-dir',type=Path,default=Path(__file__).with_name('table_point_support'))
    args=p.parse_args()
    source_path=args.hub_root/'hub/clearance.py'
    source=source_path.read_text();changed=propose(source)
    args.output_dir.mkdir(parents=True,exist_ok=True)
    (args.output_dir/'clearance_proposed.py').write_text(changed)
    patch=''.join(difflib.unified_diff(source.splitlines(True),changed.splitlines(True),fromfile='a/hub/clearance.py',tofile='b/hub/clearance.py'))
    (args.output_dir/'hub_clearance_table_point.patch').write_text(patch)
    (args.output_dir/'provenance.json').write_text(json.dumps({'shared_source':str(source_path.resolve()),
        'shared_source_sha256':hashlib.sha256(source.encode()).hexdigest(),
        'proposed_sha256':hashlib.sha256(changed.encode()).hexdigest(),'shared_source_modified':False,
        'behavior':'Optional normalized raw table point; None unchanged; exclusion .006m and default margin .02m unchanged'},indent=2)+'\n')
    print(args.output_dir/'hub_clearance_table_point.patch')


if __name__=='__main__':main()
