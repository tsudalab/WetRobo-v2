"""Bind explicitly reviewed blocker IDs to a fresh stationary scene, 2026-10-13.

Caller must review the diagnostic image first. This creates a native validated
exact-pixel review, retaining all other cloud points, guards and timing limits.
"""
import argparse,json,subprocess,sys
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--blockers',type=Path,required=True)
    p.add_argument('--ids',type=int,nargs='+',required=True);p.add_argument('--classification',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute-output',type=Path,
                   help='Immediately dispatch native reviewed descent after capture, preventing review-age overhead')
    p.add_argument('--max-descent-m',type=float,default=.04)
    a=p.parse_args();d=json.loads(a.blockers.read_text());rows=[r for r in d['points'] if r['number'] in a.ids]
    source=json.loads(Path(d['source_report']).read_text());plan=source.get('error_report',source.get('operation',source))
    if len(rows)!=len(set(a.ids)):raise ValueError('Unknown blocker ID')
    views=a.output.parent/(a.output.stem+'-views')
    script=Path(__file__).resolve().parents[2]/'see/molmo_er_grasp/capture_views.py'
    subprocess.run([sys.executable,str(script),'--hub-root',str(a.hub_root),'--arm',plan['arm'],'--cameras',plan['camera'],'--output',str(views)],check=True,stdout=subprocess.DEVNULL)
    result={'source_report':str(Path(d['source_report']).resolve()),'arrays_sha256':d['source_arrays_sha256'],
       'raw_pixels':[r['raw_uv'] for r in rows],'reviewed_views':str((views/'report.json').resolve()),'classification':a.classification,'diagnostic':str(a.blockers)}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
    if a.execute_output is not None:
        run=Path(__file__).resolve().parents[2]/'contact/contact_seek/run.py'
        subprocess.run([sys.executable,str(run),'--hub-root',str(a.hub_root),'--arm',plan['arm'],'--camera',plan['camera'],'--max-descent-m',str(a.max_descent_m),
            '--reviewed-scene',str(a.output),'--output',str(a.execute_output),'--execute'],check=True)


if __name__=='__main__':main()
