"""Reuse the hub's appearance model with a run-local verified exemplar.

Created 2026-10-13. No shared object labels are changed. The exemplar's mask
must have been visually reviewed. Full-frame search uses appearance, never old
pixel coordinates; this is an instance tracker, not new-site object recognition.
"""
import io,json,hashlib
import numpy as np
from PIL import Image


def find_instance(source, frame, plane):
    from hub import objects,vision
    from hub.segment import _jpeg
    archive=np.load(source)
    rgb,mask=archive['rgb'],archive['cap_mask'].astype(bool)
    if not mask.any():raise ValueError('Empty exemplar')
    feature_path=source.with_suffix('.instance-feature.json')
    digest=hashlib.sha256(source.read_bytes()).hexdigest()
    cached=json.loads(feature_path.read_text()) if feature_path.exists() else {}
    if cached.get('source_sha256')==digest:
        feature=cached['feature']
    else:
        reply=objects._request({'op':'describe'},_jpeg(rgb),objects._png(mask))
        feature=json.loads(reply[0])['feature']
        feature_path.write_text(json.dumps({'source':str(source),'source_sha256':digest,'feature':feature})+'\n')
    reply=objects._request({'op':'find','exemplars':[feature],'candidates':3},_jpeg(frame.rgb))
    header=json.loads(reply[0]);found=[]
    reference_fraction=float(mask.mean())
    for result,part in zip(header['results'],reply[1:]):
        detected=np.asarray(Image.open(io.BytesIO(part)))>127
        if not detected.any():continue
        yy,xx=np.nonzero(detected)
        area_ratio=float(detected.mean()/reference_fraction)
        found.append({'match':float(result['match']),'sam_score':float(result['sam_score']),
          'box_rgb_xyxy':[int(xx.min()),int(yy.min()),int(xx.max()),int(yy.max())],
          'accepted':bool(result['match']>=.88 and result['sam_score']>=.85 and .25<=area_ratio<=4),
          'area_ratio_to_exemplar':area_ratio,'measurement':vision.measure_mask(frame,detected,plane),'_mask':detected})
    distinct=[]
    for item in sorted(found,key=lambda x:-x['match']):
        if all((item['_mask']&other['_mask']).sum()/max(1,(item['_mask']|other['_mask']).sum())<.5 for other in distinct):distinct.append(item)
    return {'found':distinct,'source':str(source),'kind':'run_local_hub_appearance_exemplar'}
