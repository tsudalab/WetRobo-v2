"""Green reset8 held-landmark and grid handoff, first bench use 2026-12-12.

find_api(point_from_picks, rack_holes.grid) returned no composition. Calls the
existing green_reset6 phases; no motion implementation, thresholds or guards.
"""
import argparse, importlib.util, json
from pathlib import Path
spec=importlib.util.spec_from_file_location("reset6",Path(__file__).resolve().parents[1]/"green_reset6/run.py")
previous=importlib.util.module_from_spec(spec);spec.loader.exec_module(previous)
def run(cfg,phase,out,dry=False):
    if phase!="held_grid":
        return previous.run(cfg,phase,out,dry)
    out.mkdir(parents=True,exist_ok=True)
    previous.run(cfg,"reviewed_held",out/"held",True)
    previous.run(cfg,"grid",out/"grid",True)
    result={"held_report":str(out/"held/phase/report.json"),"grid_report":str(out/"grid/grid.json")}
    (out/"report.json").write_text(json.dumps(result,indent=2))
    print(json.dumps(result),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--config",type=Path,required=True);p.add_argument("--phase",required=True)
    p.add_argument("--output",type=Path,required=True);p.add_argument("--dry-run",action="store_true")
    a=p.parse_args();run(json.loads(a.config.read_text()),a.phase,a.output,a.dry_run)
