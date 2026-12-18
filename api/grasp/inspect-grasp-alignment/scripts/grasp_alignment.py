"""Portable, deterministic image overlays for grasp alignment; checked 2026-10-17.

Analyze a manually reviewed projected rectangular face and corresponding finger
landmarks on the same image. SVG embeds original image bytes unchanged. This
module has no robot, network, calibration, segmentation or actuator dependency.
"""
import argparse
import base64
import hashlib
import io
import json
import math
from pathlib import Path

from PIL import Image


def _points(values, count, size, space):
    if not isinstance(values, (list, tuple)) or len(values) != count:
        raise ValueError(f'Expected {count} points')
    result = []
    for point in values:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError('Expected x,y pairs')
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in point):
            raise ValueError('Coordinates must be numbers')
        x, y = map(float, point)
        if not all(map(math.isfinite, (x, y))):
            raise ValueError('Coordinates must be finite')
        if space == 'normalized':
            if not (0 <= x <= 1 and 0 <= y <= 1):
                raise ValueError('Normalized coordinates must be in [0,1]')
            x, y = x * (size[0]-1), y * (size[1]-1)
        if not (0 <= x <= size[0]-1 and 0 <= y <= size[1]-1):
            raise ValueError('Point outside the image')
        result.append([x, y])
    return result


def _midpoint(a, b):
    return [(a[i]+b[i])/2 for i in (0, 1)]


def _angle(line):
    dx, dy = [line[1][i]-line[0][i] for i in (0, 1)]
    if math.hypot(dx, dy) < 1e-6:
        raise ValueError('Line endpoints must be distinct')
    return math.degrees(math.atan2(dy, dx))


def validate_selection_source(image_bytes, selection):
    """Validate exact-image provenance shared by 2D and RGB-D measurements."""
    digest = hashlib.sha256(image_bytes).hexdigest()
    if selection.get('schema_version') != 1:
        raise ValueError('Expected selection schema_version 1')
    if selection.get('image_sha256') != digest:
        raise ValueError('Selection belongs to a different image; reselect/review')
    with Image.open(io.BytesIO(image_bytes)) as image:
        size, fmt = image.size, image.format
        if image.getexif().get(274, 1) != 1:
            raise ValueError('Select on an explicitly oriented image, not EXIF-dependent coordinates')
    if fmt not in ('JPEG', 'PNG') or min(size) < 2:
        raise ValueError('Expected a JPEG or PNG at least 2x2')
    if selection.get('image_size_px') != list(size):
        raise ValueError('Selection image dimensions differ')
    space = selection.get('coordinate_space')
    if space not in ('pixels', 'normalized'):
        raise ValueError('Declare pixels or normalized coordinate_space')
    for key in ('finger_landmark', 'provenance'):
        if not isinstance(selection.get(key), str) or not selection[key].strip():
            raise ValueError(f'{key} must describe the actual selection')
    return digest, size, fmt, space


def analyze_alignment(image_bytes, selection):
    """Return projected face/finger geometry from exact-image manual selections.

    face_corners=[A,B,C,D] gives the midline of AD and BC; reference_line gives
    an explicitly reviewed in-plane direction. Neither establishes a 3D plane.
    """
    digest, size, fmt, space = validate_selection_source(image_bytes, selection)
    # A circular cap has no four corners. Accept its explicitly reviewed
    # in-plane reference instead of inventing a rectangular object face.
    direct = 'reference_line' in selection
    if direct and 'face_corners' in selection:
        raise ValueError('Select reference_line or face_corners, not both')
    if direct:
        for key in ('target_id', 'face_landmark'):
            if not isinstance(selection.get(key), str) or not selection[key].strip():
                raise ValueError(f'{key} must describe the actual selection')
        corners = []
        face_line = _points(selection['reference_line'], 2, size, space)
    else:
        corners = _points(selection.get('face_corners'), 4, size, space)
    fingers = _points(selection.get('finger_points'), 2, size, space)
    turns = []
    for i in range(len(corners)):
        a,b,c = corners[i], corners[(i+1)%4], corners[(i+2)%4]
        turns.append((b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0]))
    if corners and not (all(t > 1e-8 for t in turns) or all(t < -1e-8 for t in turns)):
        raise ValueError('Face must be a nondegenerate convex quadrilateral in boundary order')
    if corners:
        face_line = [_midpoint(corners[0],corners[3]), _midpoint(corners[1],corners[2])]
    face_angle, finger_angle = _angle(face_line), _angle(fingers)
    difference = abs((finger_angle-face_angle+90)%180-90)
    return dict(schema_version=1, source_sha256=digest, image_size_px=list(size),
        mime_type='image/jpeg' if fmt == 'JPEG' else 'image/png',
        target_id=selection.get('target_id'),
        reference_kind='reviewed_face_line' if direct else 'quadrilateral_midline',
        face_corners_px=corners, face_line_px=face_line, finger_line_px=fingers,
        face_direction_deg=face_angle, finger_direction_deg=finger_angle,
        projected_angle_difference_deg=difference,
        face_line_length_px=math.dist(*face_line), finger_line_length_px=math.dist(*fingers),
        selection=selection, hardware_motion=False, original_raster_modified=False,
        alignment_verified=False, grasp_verified=False,
        limitation='Manual image-space geometry only. Projected parallelism does not prove 3D alignment, depth overlap, clearance, contact or a grasp; it is not a wrist-roll command.')


def _svg(image_bytes, result, viewbox, output_size):
    width,height = result['image_size_px']
    payload = base64.b64encode(image_bytes).decode('ascii')
    x,y,vw,vh = viewbox
    # Relative stroke widths preserve visibility across camera resolutions.
    stroke = max(vw,vh)*0.002
    font = max(vw,vh)*0.022
    points = ' '.join(f'{p[0]:.6f},{p[1]:.6f}' for p in result['face_corners_px'])
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{output_size[0]}" height="{output_size[1]}" viewBox="{x} {y} {vw} {vh}">',
           f'<image width="{width}" height="{height}" xlink:href="data:{result["mime_type"]};base64,{payload}"/>']
    if result['face_corners_px']:
        out.append(f'<polygon points="{points}" fill="none" stroke="#ff3028" stroke-width="{stroke}"/>')
    for name,point in zip('ABCD',result['face_corners_px']):
        px,py = point
        out.append(f'<circle cx="{px}" cy="{py}" r="{stroke}" fill="#ff3028"/>')
        out.append(f'<text x="{px}" y="{py-font*.4}" font-family="DejaVu Sans" font-size="{font}" fill="#ff3028">{name}</text>')
    for line,color,labels in [(result['face_line_px'],'#00dfff',None),
                              (result['finger_line_px'],'#ffea00','PQ')]:
        (x0,y0),(x1,y1) = line
        out.append(f'<line x1="{x0}" y1="{y0}" x2="{x1}" y2="{y1}" stroke="{color}" stroke-width="{stroke}"/>')
        if labels:
            for label,(px,py) in zip(labels,line):
                out.append(f'<circle cx="{px}" cy="{py}" r="{stroke}" fill="{color}"/>')
                out.append(f'<text x="{px}" y="{py-font*.4}" font-family="DejaVu Sans" font-size="{font}" fill="{color}">{label}</text>')
    out.append('</svg>')
    return ''.join(out)


def write_overlay(image_path, selection, output_dir):
    """Save original bytes, full/detail SVGs and auditable geometry; no motion."""
    image_path, output_dir = Path(image_path), Path(output_dir)
    raw = image_path.read_bytes()
    result = analyze_alignment(raw, selection)
    width,height = result['image_size_px']
    all_points = result['face_corners_px']+result['face_line_px']+result['finger_line_px']
    lo = [min(p[i] for p in all_points) for i in (0,1)]
    hi = [max(p[i] for p in all_points) for i in (0,1)]
    margin = max(hi[0]-lo[0],hi[1]-lo[1])*0.25
    lo = [max(0,v-margin) for v in lo]
    hi = [min(bound,v+margin) for bound,v in zip((width,height),hi)]
    crop = [*lo,hi[0]-lo[0],hi[1]-lo[1]]
    result['detail_viewbox_px'] = crop
    output_dir.mkdir(parents=True,exist_ok=False)
    suffix = '.jpg' if result['mime_type']=='image/jpeg' else '.png'
    (output_dir/('source'+suffix)).write_bytes(raw)
    (output_dir/'selection.json').write_text(json.dumps(selection,indent=2)+'\n')
    (output_dir/'report.json').write_text(json.dumps(result,indent=2)+'\n')
    (output_dir/'overview.svg').write_text(_svg(raw,result,[0,0,width,height],[width,height]))
    display_width = 1000
    (output_dir/'detail.svg').write_text(_svg(raw,result,crop,[display_width,round(display_width*crop[3]/crop[2])]))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image',type=Path,required=True)
    parser.add_argument('--selection',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    result = write_overlay(args.image,json.loads(args.selection.read_text()),args.output)
    print(json.dumps({k:result[k] for k in ('source_sha256','projected_angle_difference_deg','hardware_motion','alignment_verified')}))


if __name__=='__main__':main()
