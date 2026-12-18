"""Compatibility entry for the shared rotation verifier, 2026-10-23."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'reach-tool-angle/scripts'))
from verify_rotation import main

if __name__=='__main__':main()
