"""Read public arm event log after client interruption, without motion; 2026-10-18."""
import argparse,sqlite3,json
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--since',type=float,required=True);p.add_argument('--arm',required=True);a=p.parse_args()
con=sqlite3.connect('file:'+str(a.hub_root/'state/hub.sqlite')+'?mode=ro',uri=True)
rows=con.execute('SELECT unix_s,arm,kind,holder,detail FROM events WHERE unix_s>=? AND arm=? ORDER BY unix_s',(a.since,a.arm)).fetchall()
print(json.dumps([dict(zip(('unix_s','arm','kind','holder','detail'),r)) for r in rows],indent=2))
