"""Show a saved candidate jaw path and tool sweep on unchanged camera evidence.

2026-10-19. Read-only rendering; no robot connection, motion or new clearance
claim. Cyan is the nominal articulated prediction. Dashed amber is only an
unvalidated next-leg concept. The original robot image remains in the background.
"""
import argparse,json,shutil
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
p=argparse.ArgumentParser(description=__doc__)
for name in ('report','target','output','publish'):p.add_argument('--'+name,type=Path,required=True)
a=p.parse_args();report=json.loads(a.report.read_text());audit=report['audit'];data=np.load(audit['evidence']['arrays_path'])
raw=Image.fromarray(data['rgb']);background=raw.rotate(-90,expand=True).convert('RGB');w,h=background.size
T=data['transform'];fx,fy,cx,cy=data['intrinsics'];offset=report['plan']['tool_profile']['jaw_point_link6_m'][2]
jaw=data['origins']+offset*data['rotations'][:,:,2];cap=np.array(json.loads(a.target.read_text())['selections']['cap']['point_robot_m'])
def project(points):
 camera=(np.asarray(points)-T[:3,3])@np.linalg.inv(T[:3,:3]).T
 uv=camera[:,:2]/camera[:,2,None]*[fx,fy]+[cx,cy]
 return np.c_[raw.height-1-uv[:,1],uv[:,0]]
path=project(jaw);target=project(cap[None])[0]
font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',18)
small=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',15)
cyan=(0,225,255);amber=(255,190,30);green=(70,255,110)
def arrow(draw,p0,p1,color,width=4):
 p0,p1=np.array(p0),np.array(p1);draw.line([tuple(p0),tuple(p1)],fill=color,width=width)
 v=p1-p0;n=np.linalg.norm(v)
 if n<1:return
 v/=n;normal=np.array([-v[1],v[0]])
 draw.polygon([tuple(p1),tuple(p1-13*v+6*normal),tuple(p1-13*v-6*normal)],fill=color)
def labelled(draw,point,text,color,offset_xy=(10,8)):
 x,y=point;draw.ellipse((x-6,y-6,x+6,y+6),fill=color,outline='black',width=1)
 pos=(x+offset_xy[0],y+offset_xy[1]);box=draw.textbbox(pos,text,font=small);draw.rectangle((box[0]-3,box[1]-2,box[2]+3,box[3]+2),fill='black');draw.text(pos,text,font=small,fill=color)
def render(index,static=False):
 im=Image.new('RGB',(w,h+112),(20,25,30));im.paste(background,(0,0));draw=ImageDraw.Draw(im)
 draw.line([tuple(x) for x in path],fill='black',width=7);draw.line([tuple(x) for x in path],fill=cyan,width=4)
 for f in (.35,.7,1.):
  k=max(1,int(f*(len(path)-1)));arrow(draw,path[max(0,k-5)],path[k],cyan)
 for t0 in np.arange(0,1,.12):
  draw.line([tuple(path[-1]*(1-t0)+target*t0),tuple(path[-1]*(1-min(1,t0+.06))+target*min(1,t0+.06))],fill=amber,width=3)
 tool=data['tool_local'];tool=tool[::max(1,len(tool)//4500)]
 points=tool@data['rotations'][index].T+data['origins'][index]
 for x,y in project(points):
  if 0<=x<w and 0<=y<h:draw.point((x,y),fill=cyan)
 labelled(draw,path[0],'Start (model)',green,(10,12));labelled(draw,path[-1],'Turn waypoint',cyan,(-145,-28));labelled(draw,target,'Cap',amber,(-40,12))
 draw.text((15,h+8),'PLANNED ONLY - robot has not executed this candidate',font=font,fill='white')
 draw.text((15,h+37),'Cyan: predicted jaw path / tool pose. Amber dashed: next approach, NOT checked.',font=small,fill='white')
 draw.text((15,h+60),f'Fresh preflight: minimum modeled tool clearance {audit["min_clearance_m"]*1000:.1f} mm.',font=small,fill='white')
 draw.text((15,h+83),'Background arm is the real starting image; cyan tool is the prediction.',font=small,fill='white')
 return im
a.output.mkdir(parents=True,exist_ok=False);a.publish.mkdir(parents=True,exist_ok=True)
render(len(path)-1,True).save(a.output/'candidate-route.png')
indices=np.unique(np.linspace(0,len(path)-1,40).astype(int));frames=[render(i) for i in indices]
frames[0].save(a.output/'candidate-start.png')
frames[0].save(a.output/'candidate-route.gif',save_all=True,append_images=frames[1:],duration=100,loop=0)
for name in ('candidate-route.png','candidate-route.gif'):shutil.copy2(a.output/name,a.publish/('run13-'+name))
(a.output/'report.json').write_text(json.dumps(dict(source=str(a.report),motion_commanded=False,jaw_path_m=jaw.tolist(),target_m=cap.tolist(),next_leg_checked=False),indent=2)+'\n')
print(json.dumps(dict(image=str(a.output/'candidate-route.png'),animation=str(a.output/'candidate-route.gif'),published=[str(a.publish/('run13-'+x)) for x in ('candidate-route.png','candidate-route.gif')])))
