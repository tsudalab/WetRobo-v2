"""Compatibility entry for shared landmark planning, refactored 2026-10-24."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'carry/bottle_to_front'))
from plan_from_landmark import main
if __name__=='__main__':main()
