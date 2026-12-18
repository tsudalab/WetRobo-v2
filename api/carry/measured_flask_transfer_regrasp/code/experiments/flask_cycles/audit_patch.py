"""Identify invalid UTF-8 in the exact patch captured by hub submission.

Created 2026-10-13. Read-only git; prints the affected file header, never binary
payload. Used to diagnose prior submission failure before another submission.
"""
import json,subprocess,argparse
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    base=subprocess.check_output(['git','merge-base','main','HEAD']).decode().strip()
    data=subprocess.check_output(['git','diff',f'{base}..HEAD'])
    result={'patch_bytes':len(data),'utf8_valid':True}
    try:data.decode('utf8')
    except UnicodeDecodeError as exc:
        start=data.rfind(b'diff --git ',0,exc.start);end=data.find(b'\n',start)
        result.update(utf8_valid=False,byte_offset=exc.start,file_header=data[start:end].decode('utf8','replace'))
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))


if __name__=='__main__':main()
