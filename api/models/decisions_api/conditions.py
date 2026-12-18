"""Deterministic camera orientation and hub-box crops, with explicit provenance."""
import hashlib
import json
import math
from PIL import Image

MODES=('upright','sideways','crop','text_only')


def prepare(frame, data, out):
    source=data/frame['image']
    if hashlib.sha256(source.read_bytes()).hexdigest()!=frame['image_sha256']:
        raise ValueError('Image checksum mismatch')
    # Never silently use today's camera rotation for a historical frame.
    rotation=frame['display_rotated_cw_deg']
    if rotation not in (0,90,180,270): raise ValueError('Unsupported camera display rotation')
    folder=out/'images'/frame['id']; folder.mkdir(parents=True,exist_ok=True)
    raw=Image.open(source).convert('RGB')
    upright=source
    if rotation:
        upright=folder/'upright.jpg'
        raw.rotate(-rotation,expand=True).save(upright,quality=95)
    result={'sideways':dict(path=source,rotation_cw_deg=0),
            'upright':dict(path=upright,rotation_cw_deg=rotation),
            'text_only':dict(path=None)}
    measurements=json.loads((data/frame['measurements']).read_text())
    # The predeclared fallback allows absent-flask views to remain in this condition.
    selected=None
    for name in ('culture_flask','gripper'):
        hits=[x for x in measurements['find_object'].get(name,{}).get('found',[]) if x['accepted']]
        if len(hits)==1:
            selected=(name,hits[0]['box_rgb_xyxy']); break
    if selected is None:
        result['crop']=dict(path=None,skip_reason='No unique accepted flask or gripper detection')
        return result
    name,(x0,y0,x1,y1)=selected
    cx,cy=(x0+x1)/2,(y0+y1)/2
    width,height=(x1-x0)*2,(y1-y0)*2
    box=[max(0,math.floor(cx-width/2)),max(0,math.floor(cy-height/2)),
         min(raw.width,math.ceil(cx+width/2)),min(raw.height,math.ceil(cy+height/2))]
    if box[2]<=box[0] or box[3]<=box[1]: raise ValueError('Empty crop')
    crop=raw.crop(box).rotate(-rotation,expand=True)
    scale=384/max(crop.size)
    crop=crop.resize((max(1,round(crop.width*scale)),max(1,round(crop.height*scale))),Image.Resampling.LANCZOS)
    path=folder/'crop.jpg'; crop.save(path,quality=95)
    result['crop']=dict(path=path,rotation_cw_deg=rotation,anchor=name,
        detection_box_xyxy=[x0,y0,x1,y1],crop_box_xyxy=box,box_expansion=2,
        output_size=list(crop.size),longest_side_px=384)
    return result


def truth_for(frame,mode,question):
    unknown=dict(value=None,status='unknown',reason='No reviewed label for this question',evidence={})
    if mode=='crop':
        # Cropping can remove the gripper or competing objects: full-image labels
        # are not automatically valid for the transformed image.
        return frame.get('crop_ground_truth',{}).get(question,unknown)
    return frame['ground_truth'].get(question,unknown)
