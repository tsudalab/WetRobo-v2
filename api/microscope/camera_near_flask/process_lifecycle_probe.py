"""Check local long-running tool-process lifecycle without robot access; 2026-10-18."""
import argparse,json,os,signal,time
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--seconds',type=int,default=20);a=p.parse_args()
def save(event,**kw):
 with a.output.open('a') as f:f.write(json.dumps(dict(event=event,time=time.time(),pid=os.getpid(),parent=os.getppid(),**kw))+'\n')
def stop(signum,frame):
 save('signal',signum=signum);raise SystemExit(128+signum)
signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
save('start')
for i in range(a.seconds):time.sleep(1);save('heartbeat',index=i)
save('complete')
