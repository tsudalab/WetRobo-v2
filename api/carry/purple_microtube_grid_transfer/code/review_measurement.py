"""Compare current rack-grid views and reviewed tube correspondence, without motion.

Reuse audit: rack-holes.grid and tip-in-cameras.point_from_picks supply all
geometry. Per-camera results diagnose incomplete combined grids; no fit or
occupancy thresholds are changed. First trial 2026-12-11, not yet validated.
"""
import argparse
import json
import sys
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from purple_transfer import transfer

def run(config, output):
    output.mkdir(parents=True, exist_ok=True)
    frames = transfer.tic.scene(config['cameras'])
    per_camera = [transfer.rack_holes.holes(c, config['arm'], config['rack'],
        frame=frames[c], radius_mm=transfer.rack_holes.hole_radii(transfer.rack_holes.facts(config['rack'])))
        for c in config['cameras']]
    result = {'grids': {}, 'points': {}, 'pictures': []}
    for rows in [per_camera] + [[r] for r in per_camera]:
        name = '+'.join(r['camera'] for r in rows)
        result['grids'][name] = transfer.rack_holes.grid(config['rows'], config['cols'],
            config['arm'], config['rack'], per_camera=rows, frames=frames)
    for name, picks in config.get('reviewed_picks', {}).items():
        result['points'][name] = transfer.tic.point_from_picks(config['arm'], picks,
            frames=frames, scale=1., on='upright')
    if config.get('corner_picks'):
        g=result['grids']['+'.join(config['cameras'])]
        sites=g['sites']; lookup={(s['row'],s['col']):s for s in sites}
        origin=np.array(lookup[0,0]['centre_m'])
        row=np.array(lookup[1,0]['centre_m'])-origin
        col=np.array(lookup[0,1]['centre_m'])-origin
        basis=np.array([row,col]).T
        corners=[]
        for name,pick in config['corner_picks'].items():
            p=transfer.tic.point_on_table(config['arm'],'phone5',pick,g['deck_height_mm']/1000,
                frame=frames['phone5'],scale=1.)
            idx=np.linalg.lstsq(basis,np.array(p['point_m'])-origin,rcond=None)[0]
            corners.append(dict(name=name,point=p,index_in_detected_grid=idx.tolist()))
        low=np.rint(np.min([c['index_in_detected_grid'] for c in corners],axis=0)).astype(int)
        completed=[]
        for r in range(config['rows']):
            for c in range(config['cols']):
                old=lookup.get((int(r+low[0]),int(c+low[1])),{})
                completed.append(dict(row=r,col=c,centre_m=(origin+(r+low[0])*row+(c+low[1])*col).tolist(),
                    open=old.get('open',False),views=old.get('views',[])))
        result['corner_addressed_grid']=dict(sites=completed,corner_measurements=corners,
            detected_origin_offset=low.tolist(),up=g['up'],deck_height_mm=g['deck_height_mm'],
            provenance='Existing grid lattice extended to requested dimensions using reviewed outermost corner-hole centres on recorded deck plane; no image hole counting',
            pictures=[transfer.rack_holes._draw_grid(c,frames[c],completed,config['arm']) for c in config['cameras']])
        point=np.array(result['points']['tube_rim']['point_m']);up=np.array(g['up']);up/=np.linalg.norm(up)
        ranked=sorted(completed,key=lambda s:np.linalg.norm((np.array(s['centre_m'])-point)-up*np.dot(np.array(s['centre_m'])-point,up)))
        result['source_candidates']=[dict(s,rim_m=(np.array(s['centre_m'])+up*np.dot(point-np.array(s['centre_m']),up)).tolist()) for s in ranked[:4]]
        if config.get('source_site'):
            source=next(s for s in completed if [s['row'],s['col']]==config['source_site'])
            axis_results={}
            for camera,pick in config['reviewed_picks']['tube_rim'].items():
                T=transfer.tic.transform(camera,config['arm'])
                sensor=transfer.tic.to_sensor(camera,frames[camera],*pick,scale=1.,on='upright')
                ray_origin,direction=transfer.tic.ray(T,frames[camera],sensor)
                origin=np.array(source['centre_m'])
                distance,height=np.linalg.lstsq(np.array([direction,-up]).T,origin-ray_origin,rcond=None)[0]
                gap=np.linalg.norm(ray_origin+distance*direction-origin-height*up)
                axis_results[camera]=dict(height_above_deck_mm=float(height*1000),
                    ray_to_vertical_mm=float(gap*1000),rim_m=(origin+height*up).tolist())
            result['reviewed_source']=dict(site=source,axis_measurements=axis_results,
                assumption='Tube visually upright in this reviewed grid hole; each image ray intersected with its vertical axis')
    elif config.get('source_site'):
        g=result['grids']['+'.join(config['cameras'])]
        source=next(s for s in g['sites'] if [s['row'],s['col']]==config['source_site'])
        up=np.array(g['up']);up/=np.linalg.norm(up);origin=np.array(source['centre_m'])
        axes={}
        for camera,pick in config['reviewed_picks']['tube_rim'].items():
            T=transfer.tic.transform(camera,config['arm'])
            sensor=transfer.tic.to_sensor(camera,frames[camera],*pick,scale=1.,on='upright')
            ray_origin,direction=transfer.tic.ray(T,frames[camera],sensor)
            distance,height=np.linalg.lstsq(np.array([direction,-up]).T,origin-ray_origin,rcond=None)[0]
            axes[camera]=dict(height_above_deck_mm=float(height*1000),
                ray_to_vertical_mm=float(np.linalg.norm(ray_origin+distance*direction-origin-height*up)*1000),
                rim_m=(origin+height*up).tolist())
        result['reviewed_source']=dict(site=source,axis_measurements=axes,
            assumption='Visually upright tube at named native-grid site; no camera transform modified')
    for camera, frame in frames.items():
        im = Image.fromarray(frame.rgb).rotate(-transfer.tic._rotation(camera), expand=True)
        draw = ImageDraw.Draw(im)
        for name, picks in config.get('reviewed_picks', {}).items():
            if camera in picks:
                x, y = picks[camera][0]*im.width, picks[camera][1]*im.height
                draw.ellipse((x-4,y-4,x+4,y+4), outline='red', width=2)
                draw.text((x+5,y),name,fill='red')
        image = output/(camera+'.png'); im.save(image); result['pictures'].append(str(image))
    transfer.save(output/'report.json', result)
    print(json.dumps({'points': result['points'], 'pictures': result['pictures'],
        'corner_addressing':result.get('corner_addressed_grid'), 'source_candidates':result.get('source_candidates'),
        'reviewed_source':result.get('reviewed_source'),
        'grids': {n: {k:g.get(k) for k in ('ok','complete','extent','pictures','fit_rms_mm','pitch_mm','why')}
                  for n,g in result['grids'].items()}}))

if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('--config',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();run(json.loads(a.config.read_text()),a.output)
