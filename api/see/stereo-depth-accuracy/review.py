"""Use bench-camera-accuracy's projections as a check on hand-marked and touched feature correspondence."""
from paired import *
def project(run,name,points):
    d=run/name/'burst'
    C=camera(d,'d405',X=read(run/'handeye.json'))
    for p in points:
        print(name,np.round(p,1),proj(C,p).round(1),'range',round(np.linalg.norm(C[0][:3,3]-p)))
if __name__=='__main__' and sys.argv[1]!='gallery':
    for d in sys.argv[2:]: project(Path('run'),d,json.loads(sys.argv[1]))

def gallery(run,out):
    """Bundle review frames so the report remains legible after raw arrays and frames are archived."""
    import base64
    def inline(f):
        im=cv2.imread(str(f))
        data=cv2.imencode('.jpg',im,[cv2.IMWRITE_JPEG_QUALITY,87])[1].tobytes()
        return '<img src="data:image/jpeg;base64,'+base64.b64encode(data).decode()+'">'
    html=['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Arm4 depth study · evidence</title><style>body{font:17px/1.45 system-ui;color:#1b3144;max-width:1130px;margin:auto;padding:2%}img{max-width:100%}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:9px}h2{margin-top:2em}</style><h1>Arm4 · D405 depth study</h1><p>Left table · 16 December 2026. The four yellow strokes surround the sample centre in the first exposure of each burst.</p>',inline(out/'marks.jpg')]
    html.append('<h2>Contact evidence</h2><p>From left to right, the pre-touch vertical projection in red, wrist view at the selected onset, then side view. The contacts on the flask and tube required manual review. Images alone cannot determine the first instant of contact.</p>')
    for name,(pre,touch) in {'Table mark':('markPre3','markTouch2'),'Green deck':('rackNear','rackTouch'),'Pink cap':('capPre','capTouch'),'Clear top':('midPre','midTouch'),'Clear edge':('facePre','edgeTouch'),'Clear tube':('tubePre','tubeTouch')}.items():
        r=read(run/touch/'review.json')
        html.extend([f'<h3>{name} · {r["elapsed"]:.2f} s into descent</h3><section>',inline(run/pre/'below.png'),inline(run/touch/'d405-contact.jpg'),inline(run/touch/'side-contact.jpg'),'</section>'])
    html.extend(['<h2>After folding</h2><section>',inline(run/'folded/side0.png'),inline(run/'folded/orbbec0.png'),'</section></html>'])
    (out/'evidence.html').write_text(''.join(html))

if __name__=='__main__' and sys.argv[1]=='gallery':
    gallery(Path(sys.argv[2]),Path(sys.argv[3]))
