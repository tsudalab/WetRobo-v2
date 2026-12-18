"""Bench session alias for the shared reviewed rotation API, 2026-10-23."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'reach-tool-angle/scripts'))
from reviewed_trial import main

if __name__=='__main__':main(default_config=Path(__file__).with_name('session.json'))
