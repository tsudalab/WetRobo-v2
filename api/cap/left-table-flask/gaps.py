"""Compare projected rim-to-shoulder gap on reviewed fixed profile strips.
Reuses inclined_stroke.wrist_gap. 16 Dec 2026. No hidden-lip interpolation."""
from cycle import st,Path,np,sys,read,dump
def profile(file,config):
    snap={'frames':[dict(raw=str(file),url=str(file),camera='orbbec',display_rotated_cw_deg=0)]}
    return [st.wrist_gap(snap,'orbbec',x,config['shoulder'],config['rim'],half_width=2,bright_shoulder=True) for x in config['columns']]
if __name__=='__main__':
    p=Path(sys.argv[1]);cfg=read(p/'profile.json')
    for f in sys.argv[2:]:
        d=p/f
        rows=profile(d/'orbbec0.png',cfg)
        dump(d/'gap.json',rows)
        print(f,[(r['rim'],r['shoulder'],r['gap_px']) for r in rows])
