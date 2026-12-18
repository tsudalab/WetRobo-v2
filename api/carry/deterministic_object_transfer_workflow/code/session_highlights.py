"""Export English, explicitly edited highlights from a durable actual-frame ledger.

Created 2026-10-13. No robot commands and no recorder lifecycle changes. Planning
can run while recording; it includes only completed action receipts covered by
saved frames. Long preflight waits can be trimmed by editorial image change,
with three-second padding. This is editing, never physical-outcome inference.
"""
import argparse
import bisect
from datetime import datetime,timezone
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import time
import numpy as np
from PIL import Image,ImageDraw,ImageFont,ImageFilter
from summarize_live import dispatch_status

W,H,FPS=960,848,10


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def ledger_rows(session):
    lines=(session/'frames.jsonl').read_text().splitlines(keepends=True)
    rows=[]
    for index,line in enumerate(lines):
        try: row=json.loads(line)
        except json.JSONDecodeError:
            if index==len(lines)-1 and not line.endswith('\n'): break
            raise
        if rows and row['frame_unix_s']<=rows[-1]['frame_unix_s']:
            raise ValueError('Frame ledger timestamps are not strictly increasing')
        rows.append(row)
    if not rows: raise ValueError('No camera frames')
    return rows


def merged_ledgers(sessions):
    rows=[];coverage=[];metadata=[]
    for session in sessions:
        session=Path(session).resolve()
        part=ledger_rows(session)
        for row in part:
            rows.append({**row,'session':str(session)})
        state=json.loads((session/'session.json').read_text())
        metadata.append({'directory':str(session),'status':state.get('status'),
            'end_reason':state.get('end_reason'),'started_unix_s':state.get('started_unix_s'),
            'ended_unix_s':state.get('ended_unix_s')})
        coverage.append([part[0]['frame_unix_s'],part[-1]['frame_unix_s']])
    # Overlapping sessions can contain the same camera timestamp.
    unique={}
    for row in rows: unique.setdefault(row['frame_unix_s'],row)
    rows=[unique[key] for key in sorted(unique)]
    intervals=[]
    for start,end in sorted(coverage):
        if intervals and start<=intervals[-1][1]:
            intervals[-1][1]=max(intervals[-1][1],end)
        else: intervals.append([start,end])
    return rows,intervals,metadata


def gap_images(native,rotation):
    images=[]
    for key,label in (('image_before','Before'),('image_after','After')):
        evidence=native.get(key,{})
        path=Path(evidence.get('local',''))
        if path.is_file() and 'frame_unix_s' in evidence:
            images.append({'path':str(path.resolve()),'sha256':sha(path),
                'rotation_cw':rotation if evidence.get('raw_unrotated') else 0,
                'source_frame_unix_s':evidence['frame_unix_s'],'image_label':label})
    return images


def split_coverage(events,coverage):
    """Never span an unrecorded interval by holding a previous camera frame."""
    result=[]
    for event in events:
        if event['kind']!='clip':
            result.append(event);continue
        start,end=event['source_start_s'],event['source_end_s']
        covered=[(max(start,a),min(end,b)) for a,b in coverage if a<end and b>start]
        cursor=start;pieces=[]
        for a,b in covered:
            if a>cursor: pieces.append(('gap',cursor,a))
            pieces.append(('clip',a,b));cursor=b
        if cursor<end: pieces.append(('gap',cursor,end))
        for kind,a,b in pieces:
            if kind=='clip':
                result.append({**event,'source_start_s':a,'source_end_s':b,'sort_time':a})
                continue
            images=event.get('gap_fallback_images',[])
            if images:
                for index,ref in enumerate(images):
                    result.append({**event,**ref,'kind':'still','sort_time':a+index*.001,'duration_s':4,
                        'title':f"Recording gap: {ref['image_label'].lower()} image",
                        'note':'Actual native-action still. Movement during this interval was not recorded.',
                        'missing_video_start_s':a,'missing_video_end_s':b,'original_event_title':event['title']})
            else:
                result.append({**event,'kind':'gap_card','sort_time':a,'duration_s':3,
                    'title':'Recording gap: video unavailable',
                    'note':'This interval has no recorded camera video. Refer to the saved action evidence.',
                    'missing_video_start_s':a,'missing_video_end_s':b,'original_event_title':event['title']})
    return sorted(result,key=lambda item:item['sort_time'])


def changed_interval(session,rows,start,end,coverage=None):
    """Editorial trim only; keep the whole motion candidate span plus padding."""
    if coverage is not None and not any(start>=a and end<=b for a,b in coverage):
        return start,end,{'method':'whole interval; recording gap must remain explicit'}
    candidates=[r for r in rows if start<=r['frame_unix_s']<=end]
    if end-start<=18 or len(candidates)<3:
        return start,end,{'method':'whole completed primitive interval'}
    changes=[];previous=None;previous_time=None
    for row in candidates:
        if previous_time is not None and row['frame_unix_s']-previous_time<.45:
            continue
        with Image.open(Path(row.get('session',session))/row['file']) as pic:
            current=np.asarray(pic.convert('L').resize((192,144)).filter(ImageFilter.GaussianBlur(.7)),dtype=float)
        if previous is not None:
            fraction=float(np.mean(np.abs(current-previous)>18))
            if fraction>=.002:
                changes.append(row['frame_unix_s'])
        previous=current;previous_time=row['frame_unix_s']
    if not changes:
        # No automatic evidence of movement: preserve the complete interval.
        return start,end,{'method':'whole interval; no editorial change trigger'}
    # Keep the full tail through subprocess exit and the post-cleanup frame.
    return max(start,changes[0]-3),end,{
        'method':'editorial first image change minus 3 s; retain complete cleanup tail',
        'changed_frame_count':len(changes),'pixel_threshold_255':18,
        'changed_fraction_threshold':.002,'physical_motion_detector':False}


def make_plan(trial,session):
    sessions=list(session) if isinstance(session,(list,tuple)) else [session]
    session=Path(sessions[0])
    rows,coverage,session_metadata=merged_ledgers(sessions)
    first,last=rows[0]['frame_unix_s'],rows[-1]['frame_unix_s']
    rotation=json.loads((session/'session.json').read_text()).get('camera_rotation_cw_deg',0)
    events=[]
    obs_path=trial/'target_point/observation.json'
    if obs_path.exists():
        obs=json.loads(obs_path.read_text())
        raw=Path(obs['target_observations'][-1]['raw_image'])
        events.append({'kind':'still','sort_time':first-1,'path':str(raw.resolve()),
            'sha256':sha(raw),'rotation_cw':obs.get('display_rotation_cw',0),'duration_s':5,
            'target_box_raw':obs['target_observations'][-1].get('box_raw_xyxy'),
            'title':'Find and localize the flask',
            'note':'Actual localization image. This search image predates the continuous recording.'})
    titles={'descend':'Lower toward the target','close':'Close the fingers gradually',
            'lift':'Lift and check the flask','carry':'Move the flask',
            'place':'Lower toward the support','release':'Open the fingers on the support',
            'retreat':'Raise the empty fingers'}
    referenced_native_reports=set()
    for path in sorted((trial/'actions').glob('*/receipt.json')):
        receipt=json.loads(path.read_text())
        referenced_native_reports.update(str(Path(r['path']).resolve()) for r in receipt.get('primitive_reports',[]))
        start=receipt.get('started_unix_s');end=receipt.get('finished_unix_s')
        if start is None or end is None or end>last or start<first:
            continue
        phase=receipt['phase'];complete=receipt['status']=='primitive_completed'
        partial_dispatch=any(dispatch_status(entry.get('report',{}))[0] is True
                             for entry in receipt.get('primitive_reports',[]))
        original_start,original_end=max(first,start-1),min(last,end+1)
        if complete:
            clip_start,clip_end,edit=changed_interval(session,rows,original_start,original_end,coverage)
            title=titles.get(phase,phase.replace('_',' ').capitalize())
            note='Actual action excerpt at 1x. Development and preflight waits are omitted between chapters.'
        elif partial_dispatch:
            clip_start,clip_end,edit=changed_interval(session,rows,original_start,original_end,coverage)
            title='An executed step needs further correction'
            note='This action began executing, then reported an error. Completion is not established.'
        else:
            clip_end=original_end;clip_start=max(original_start,clip_end-4)
            title='An attempted step needs review'
            note='Attempt did not complete. This excerpt does not imply that physical motion occurred.'
            edit={'method':'last four seconds of incomplete primitive; explicitly labeled'}
        events.append({'kind':'clip','sort_time':clip_start,'source_start_s':clip_start,
            'source_end_s':clip_end,'original_receipt_start_s':start,'original_receipt_end_s':end,
            'title':title,'note':note,'phase':phase,'action_id':receipt['action_id'],
            'receipt':str(path.resolve()),'receipt_sha256':sha(path),'status':receipt['status'],
            'gap_fallback_images':gap_images(
                (receipt.get('primitive_reports') or [{}])[0].get('report',{}),rotation),
            'edit':edit})
    # Reviewed native repairs can run outside the action coordinator. Include
    # their own measured before/after interval, without inventing a receipt.
    video_by_prepared_dir={}
    for video_path in trial.glob('*video/report.json'):
        video=json.loads(video_path.read_text())
        command=video.get('command',[])
        if video.get('kind')=='actual_camera_primitive_recording' and '--prepared' in command:
            prepared=Path(command[command.index('--prepared')+1]).resolve()
            video_by_prepared_dir[str(prepared.parent)]=(video_path,video)
    direct_paths=set(trial.glob('*/report.json'))|set(trial.glob('*/execute/report.json'))
    for path in sorted(direct_paths):
        if str(path.resolve()) in referenced_native_reports: continue
        report=json.loads(path.read_text())
        if 'dispatch_attempted' not in report: continue
        if path.parent.name!='execute' and report.get('execute_requested') is not True: continue
        after=report.get('image_after',{}).get('frame_unix_s')
        before=report.get('image_before',{}).get('frame_unix_s')
        video_pair=video_by_prepared_dir.get(str(path.parent.parent.resolve()))
        if video_pair:
            video_path,video=video_pair
            before=video['started_unix_s']
            after=max(after or 0,video['ended_unix_s'])
        if after is None or after>last or after<first: continue
        complete=bool(report['dispatch_attempted']) and not report.get('error')
        if before is None:
            if complete: continue  # A successful motion needs an actual start timestamp.
            before=after-3
        if before<first: continue
        original_start=max(first,before-1);original_end=min(last,after+1)
        if complete:
            clip_start,clip_end,edit=changed_interval(session,rows,original_start,original_end,coverage)
            is_lift='lift' in str(path.relative_to(trial))
            title='Lift after the geometric review' if is_lift else 'Lower at the newly found location'
            note=('Actual guarded lift after a geometry correction.' if is_lift else
                  'Actual bounded descent using the updated target location.')
        else:
            clip_end=original_end;clip_start=max(original_start,clip_end-4)
            title='A direct recovery attempt needs review'
            note=('Preflight refused this attempt before movement.' if not report['dispatch_attempted'] else
                  'This executed attempt required further correction.')
            edit={'method':'last four seconds of direct incomplete attempt'}
        event={'kind':'clip','sort_time':clip_start,'source_start_s':clip_start,'source_end_s':clip_end,
            'title':title,'note':note,'direct_report':str(path.resolve()),
            'direct_report_sha256':sha(path),'status':'completed' if complete else 'needs_review',
            'dispatch_attempted':report['dispatch_attempted'],'error':report.get('error'),
            'original_report_start_s':before,'original_report_end_s':after,'edit':edit,
            'gap_fallback_images':gap_images(report,rotation)}
        if video_pair:
            event['primitive_video_report']=str(video_path.resolve())
            event['primitive_video_report_sha256']=sha(video_path)
        events.append(event)
    seen=set()
    for path in sorted(trial.glob('*/decision.json')):
        decision=json.loads(path.read_text())
        key=decision.get('request_id')
        if not key or key in seen or decision.get('choice')!='review': continue
        stamps=[]
        for frame_key in decision.get('viewed_frame_keys',[]):
            try: stamps.append(int(frame_key.split(':',1)[1])/1e9)
            except (ValueError,IndexError): pass
        if not stamps: continue
        stamp=max(stamps)
        if not first<=stamp<=last: continue
        seen.add(key)
        verdict=decision.get('verdict','unknown')
        labels={'held':'Image review: flask body is visibly held',
                'empty':'Image review: flask was not held',
                'supported':'Image review: flask rests on the support',
                'released':'Image review: fingers are separated from the flask'}
        events.append({'kind':'clip','sort_time':stamp,'source_start_s':max(first,stamp-1),
            'source_end_s':min(last,stamp+3),'title':labels.get(verdict,'Image review'),
            'note':'LLM visual review after an uncertain check. Qualitative evidence; not a force measurement.',
            'decision':str(path.resolve()),'decision_sha256':sha(path),'verdict':verdict,
            'reason':decision.get('reason')})
    events=split_coverage(events,coverage)
    return {'schema':1,'kind':'edited_actual_session_highlights','caption_language':'en',
        'trial':str(trial.resolve()),'session':str(session.resolve()),
        'sessions':[str(Path(part).resolve()) for part in sessions],
        'recording_sessions':session_metadata,'video_coverage_intervals':coverage,'created_unix_s':time.time(),
        'recording_status_at_plan':session_metadata[-1]['status'],
        'source_last_frame_at_plan':last,'playback_speed':1,'fps':FPS,
        'continuous_recording':False,'events':events,
        'limitations':['Edited excerpts: development/preflight waits and gaps between chapters are omitted.',
            'Separate recording sessions have uncovered intervals; these use labeled still evidence or gap cards.',
            'The initial search is an actual localization still, not a search video.',
            'Image-change trimming is an editorial heuristic; it is not task-success verification.',
            'Per-frame timestamps and exact selected ranges are preserved in the manifest.',
            'This recording does not establish unattended operation or task success.']+
            (['A recorder ended on SIGTERM; the source of that signal is not established here.']
             if any(part['end_reason']=='signal_15' for part in session_metadata) else [])}


def compose(pic,event,stamp):
    canvas=Image.new('RGB',(W,H),'#121b27');draw=ImageDraw.Draw(canvas)
    font_path='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
    title_font=ImageFont.truetype(font_path,25);font=ImageFont.truetype(font_path,17)
    draw.text((14,8),event['title'],font=title_font,fill='white')
    label=('Actual still image' if event['kind']=='still' else
           'Recording evidence gap' if event['kind']=='gap_card' else 'ACTUAL CAMERA / 1x')
    draw.text((14,45),f'{label} | EDITED: waits omitted | {stamp}',font=font,fill='#b7cee8')
    if pic is not None:
        pic=pic.convert('RGB');pic.thumbnail((W,720))
        canvas.paste(pic,((W-pic.width)//2,78+(720-pic.height)//2))
    words=event['note'].split();line='';lines=[]
    for word in words:
        trial=f'{line} {word}'.strip()
        if draw.textlength(trial,font=font)>W-28:
            lines.append(line);line=word
        else: line=trial
    lines.append(line)
    for index,line in enumerate(lines[:2]):
        draw.text((14,803+index*22),line,font=font,fill='white')
    return canvas


def render(config,output,hub_root=None):
    plan=json.loads(config.read_text());session=Path(plan['session'])
    rows,coverage,_=merged_ledgers(plan.get('sessions',[session]));times=[r['frame_unix_s'] for r in rows]
    output.mkdir(parents=True,exist_ok=False)
    movie=output/'highlights.mp4';manifest={**plan,'config_sha256':sha(config),'chapters':[],'status':'encoding'}
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    encoder=subprocess.Popen(['ffmpeg','-hide_banner','-nostdin','-y','-v','error',
        '-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),'-i','-',
        '-an','-c:v','libx264','-threads','2','-preset','fast','-crf','21',
        '-pix_fmt','yuv420p','-movflags','+faststart',str(movie)],stdin=subprocess.PIPE)
    count=0;verified=set()
    try:
        for number,event in enumerate(plan['events']):
            for field in ('receipt','decision','direct_report','primitive_video_report'):
                if field in event and sha(event[field])!=event[field+'_sha256']:
                    raise ValueError(f'Changed event evidence: {event[field]}')
            chapter={**event,'movie_start_s':count/FPS}
            used={}
            if event['kind']=='gap_card':
                rendered=compose(None,event,'Video unavailable')
                for _ in range(math.ceil(event['duration_s']*FPS)):
                    encoder.stdin.write(rendered.tobytes());count+=1
            elif event['kind']=='still':
                if sha(event['path'])!=event['sha256']: raise ValueError('Changed localization image')
                with Image.open(event['path']) as source:
                    pic=source.convert('RGB')
                if event.get('target_box_raw'):
                    ImageDraw.Draw(pic).rectangle(event['target_box_raw'],outline='cyan',width=3)
                pic=pic.rotate(-event.get('rotation_cw',0),expand=True)
                stamp_text=(datetime.fromtimestamp(event['source_frame_unix_s'],timezone.utc).strftime('%H:%M:%S UTC')
                            if 'source_frame_unix_s' in event else 'Saved source image')
                rendered=compose(pic,event,stamp_text)
                frames=int(math.ceil(event['duration_s']*FPS))
                for _ in range(frames):
                    encoder.stdin.write(rendered.tobytes());count+=1
            else:
                start,end=event['source_start_s'],event['source_end_s']
                if start<times[0] or end>times[-1] or end<=start:
                    raise ValueError('Clip interval not covered by the actual camera ledger')
                if not any(start>=a and end<=b for a,b in coverage):
                    raise ValueError('Clip crosses an unrecorded session gap; plan must split it')
                rendered=None;old_index=None
                for frame_index in range(math.ceil((end-start)*FPS)):
                    stamp=start+frame_index/FPS
                    index=max(0,bisect.bisect_right(times,stamp)-1);row=rows[index]
                    if index!=old_index:
                        source_path=Path(row['session'])/row['file']
                        if str(source_path) not in verified:
                            if sha(source_path)!=row['sha256']: raise ValueError('Camera frame hash mismatch')
                            verified.add(str(source_path))
                        with Image.open(source_path) as source:
                            stamp_text=datetime.fromtimestamp(row['frame_unix_s'],timezone.utc).strftime('%H:%M:%S.%f')[:-3]+' UTC'
                            rendered=compose(source,event,stamp_text)
                        old_index=index;used[str(source_path)]=row
                    encoder.stdin.write(rendered.tobytes());count+=1
                chapter['source_frames']=list(used.values())
            chapter['movie_end_s']=count/FPS
            manifest['chapters'].append(chapter)
            rendered.save(output/f'chapter-{number+1:02}.jpg')
    except BaseException as exc:
        manifest.update(status='failed',error=repr(exc))
        (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        encoder.stdin.close();encoder.wait()
        raise
    encoder.stdin.close()
    if encoder.wait()!=0: raise RuntimeError('Highlights encoder failed; source evidence remains intact')
    manifest.update(status='encoded',duration_s=count/FPS,movie_sha256=sha(movie),
                    bytes=movie.stat().st_size,source_images_verified=len(verified))
    if hub_root:
        sys.path.insert(0,str(hub_root))
        from hub import registry,identity
        member=identity.current_member();public=registry.ROOT/'state/analysis'/member
        name=f'actual-session-highlights-{time.time_ns()}'
        destination=public/f'{name}.mp4'
        temporary=destination.with_suffix('.mp4.tmp');shutil.copyfile(movie,temporary);temporary.replace(destination)
        manifest['url']=f'{registry.MONITOR_URL}/analysis/{member}/{name}.mp4'
        (public/f'{name}.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({k:v for k,v in manifest.items() if k not in ('events','chapters')}))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='mode',required=True)
    p=commands.add_parser('plan');p.add_argument('--trial',type=Path,required=True)
    p.add_argument('--session',type=Path,nargs='+',required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--final-still',type=Path,help='Exact reviewed upright final evidence image')
    p.add_argument('--final-still-timestamp',type=float,help='Actual image timestamp if separately available')
    p=commands.add_parser('render');p.add_argument('--config',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True);p.add_argument('--hub-root',type=Path)
    args=parser.parse_args()
    if args.mode=='plan':
        plan=make_plan(args.trial,args.session)
        if args.final_still:
            event={'kind':'still','sort_time':plan['source_last_frame_at_plan']+1,
                'path':str(args.final_still.resolve()),'sha256':sha(args.final_still),
                'rotation_cw':0,'duration_s':6,'title':'Final view: flask released, fingers clear',
                'note':'Actual reviewed final image. Supervised commissioning; not an unattended reliability trial.'}
            if args.final_still_timestamp is not None:
                event['source_frame_unix_s']=args.final_still_timestamp
            plan['events'].append(event)
        args.output.write_text(json.dumps(plan,indent=2)+'\n')
        print(json.dumps({'config':str(args.output),'events':len(plan['events']),
            'planned_duration_s':sum(e.get('duration_s',e.get('source_end_s',0)-e.get('source_start_s',0)) for e in plan['events'])}))
    else: render(args.config,args.output,args.hub_root)


if __name__=='__main__':
    main()
