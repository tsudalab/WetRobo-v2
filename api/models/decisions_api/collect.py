"""Read-only capture using the exact hub find_object/find_objects implementations."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent


def derive(found, names):
    def best(name):
        hits = [x for x in found.get(name, {}).get('found', []) if x['accepted']]
        return hits[0] if len(hits) == 1 else None
    def label(value, status, reason, **evidence):
        return dict(value=value, status=status, reason=reason, evidence=evidence)
    def centre(item):
        a,b,c,d = item['box_rgb_xyxy']
        return ((a+c)/2, (b+d)/2)
    f, c, g = (best(n) for n in ('culture_flask', 'flask_cap', 'gripper'))
    unknown = lambda reason: label(None, 'unknown', reason)
    result = {n: unknown('Missing or ambiguous accepted hub detections') for n in
              ('flask_on_table', 'pink_cap_on', 'closest_object', 'visual_proximity')}
    if f:
        m = f['measurement']
        h = m.get('height_above_table_m')
        if h is not None and m.get('table_under_mask_centre_m') is not None:
            result['flask_on_table'] = label(abs(h) < .02, 'proxy',
                'Accepted appearance; depth within 2 cm of table. Transparent depth cannot prove support.',
                height_m=h, see_through=m.get('see_through', False),
                table_under_mask_centre_m=m['table_under_mask_centre_m'])
    if f and c:
        a,b,x,y = f['box_rgb_xyxy']; u,v = centre(c)
        margin = .1 * max(x-a,y-b)
        inside = a-margin <= u <= x+margin and b-margin <= v <= y+margin
        result['pink_cap_on'] = label(inside, 'proxy',
            'Cap centre within flask box plus 10% margin; projection cannot prove attachment or seal.',
            cap_centre=[u,v], flask_box=[a,b,x,y], margin_px=margin)
    if g:
        gc = centre(g)
        distances = {}
        for name in names:
            obj = best(name)
            if obj:
                p = centre(obj)
                distances[name] = ((gc[0]-p[0])**2+(gc[1]-p[1])**2)**.5
        if len(distances) == len(names):
            order = sorted(distances, key=distances.get)
            if distances[order[1]]-distances[order[0]] > 5:
                result['closest_object'] = label(order[0], 'measured',
                    'Nearest bounding-box centre in image pixels; >5 px margin. Not physical distance.',
                    distances_px=distances)
        if f:
            fc = centre(f); a,b,x,y = f['box_rgb_xyxy']
            length = max(x-a,y-b)
            ratio = ((gc[0]-fc[0])**2+(gc[1]-fc[1])**2)**.5 / max(1,length)
            if min(abs(ratio-1),abs(ratio-2)) > .1:
                result['visual_proximity'] = label(2 if ratio < 1 else 1 if ratio < 2 else 0,
                    'measured', 'Image centre distance / flask longest box side; not collision clearance.',
                    ratio=ratio)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--count',type=int,default=20)
    p.add_argument('--table-point',action='append',default=[],help='camera=x,y fractions, selected on a current look image')
    p.add_argument('--out',type=Path,default=HERE/'data')
    p.add_argument('--hub-root',type=Path,default=Path(os.environ.get('WETROBO_HUB_ROOT','/home/user/src/google/wetrobo-hub')))
    a=p.parse_args()
    if a.count < 1: p.error('count must be positive')
    sys.path.insert(0,str(a.hub_root))
    from hub import vision, objects
    import numpy as np
    from PIL import Image
    a.out.mkdir(parents=True,exist_ok=True)
    if (a.out/'manifest.jsonl').exists(): p.error('output already contains a manifest; choose a new --out')
    catalogue=objects.catalogue()
    (a.out/'catalogue.json').write_text(json.dumps(catalogue,indent=2)+'\n')
    provenance=dict(member='labowner',started_unix_s=time.time(),argv=sys.argv,
                    hub_sources={name:hashlib.sha256((a.hub_root/'hub'/name).read_bytes()).hexdigest()
                                 for name in ('vision.py','objects.py','segment.py')})
    (a.out/'collection.json').write_text(json.dumps(provenance,indent=2)+'\n')
    names=[x['name'] for x in catalogue if x['name']!='gripper']
    points={}
    for spec in a.table_point:
        cam,xy=spec.split('='); points[cam]=[float(x) for x in xy.split(',')]
        if len(points[cam])!=2 or not all(0<=x<=1 for x in points[cam]): p.error('Invalid table point')
    last={}; hashes=set()
    for i in range(a.count):
        for camera in ('side','overhead'):
            deadline=time.monotonic()+15
            while True:
                frame=vision.snapshot(camera)
                digest=hashlib.sha256(frame.rgb.tobytes()).hexdigest()
                if frame.age_s < 3 and frame.unix_s > last.get(camera,0) and digest not in hashes: break
                if time.monotonic()>deadline: raise RuntimeError(f'{camera}: stale or duplicate camera frames')
                time.sleep(.2)
            last[camera]=frame.unix_s; hashes.add(digest)
            ident=f'{camera}_{i:03d}'
            folder=a.out/ident; folder.mkdir()
            Image.fromarray(frame.rgb).save(folder/'rgb.jpg',quality=95)
            camera_metadata=json.loads((a.hub_root/'state/frames'/f'{camera}.json').read_text())
            rotation=camera_metadata['display_rotated_cw_deg']
            if rotation not in (0,90,180,270): raise ValueError('Unsupported camera display rotation')
            (folder/'camera_metadata.json').write_text(json.dumps(camera_metadata,indent=2)+'\n')
            np.savez_compressed(folder/'depth.npz',depth=frame.depth)
            started=time.time()
            point=points.get(camera)
            pixel=(point[0]*frame.rgb.shape[1],point[1]*frame.rgb.shape[0]) if point else None
            plane=vision.table_plane(frame,table_pixel=pixel)
            found={}; masks={}; overlay_masks=[]; boxes=[]; labels=[]
            for obj in catalogue:
                name=obj['name']
                try:
                    r=objects.find(name,frame,plane)
                    for j,item in enumerate(r['found']):
                        mask=item.pop('_mask'); masks[f'{name}_{j}']=mask
                        if item['accepted']:
                            overlay_masks.append(mask); boxes.append(item['box_rgb_xyxy']); labels.append(name)
                    found[name]=r
                except Exception as exc:
                    found[name]={'error':str(exc),'found':[]}
            np.savez_compressed(folder/'masks.npz',**masks)
            raw=dict(table_point_fraction=point,table=plane,find_object=found,find_objects=vision.objects_on_table(frame,plane),
                     analysis_started_unix_s=started,analysis_finished_unix_s=time.time(),
                     intrinsics={k:getattr(frame,k) for k in ('fx','fy','cx','cy','scale_x','scale_y')})
            (folder/'measurements.json').write_text(json.dumps(raw,indent=2)+'\n')
            overlay=vision.overlay(frame,boxes=boxes,masks=overlay_masks,labels=labels,max_width=frame.rgb.shape[1])
            (folder/'overlay.jpg').write_bytes(overlay)
            monitor=a.hub_root/'state/analysis/labowner'; monitor.mkdir(exist_ok=True,parents=True)
            (monitor/f'{time.strftime("%Y%m%d-%H%M%S")}-decisions-{ident}.jpg').write_bytes(overlay)
            record=dict(id=ident,camera=camera,unix_s=frame.unix_s,rgb_sha256=digest,
                        display_rotated_cw_deg=rotation,
                        image=f'{ident}/rgb.jpg',image_sha256=hashlib.sha256((folder/'rgb.jpg').read_bytes()).hexdigest(),
                        size=[frame.rgb.shape[1],frame.rgb.shape[0]],measurements=f'{ident}/measurements.json',
                        ground_truth=derive(found,names))
            with (a.out/'manifest.jsonl').open('a') as out: out.write(json.dumps(record)+'\n')
            print(ident,{k:(v['value'],v['status']) for k,v in record['ground_truth'].items()},flush=True)

if __name__=='__main__': main()
