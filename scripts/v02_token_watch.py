"""Foreground observer. Start at EOF, never edit usage or receipts."""
import os, json, sys, time
from pathlib import Path

def bad(row, receipt=False):
    if not isinstance(row,dict):
        return True
    if receipt:
        data=row.get("token_usage") or {}
        return not isinstance(data,dict) or str(data.get("status","UNKNOWN")).upper()=="UNKNOWN"
    if str(row.get("token_state","")).upper()=="UNKNOWN":
        return True
    return any(type(row.get(k)) is not int or row[k]<0 for k in ("in","out"))

def snapshot(root):
    out={}
    for p in (root/"state/work_core_runs").glob("*.json"):
        try:
            if not p.is_symlink():
                z=p.stat()
                out[p]=(z.st_ino,z.st_mtime_ns,z.st_size)
        except FileNotFoundError:
            continue
    return out

def follow(root, once=False):
    if os.getenv("V02_TOKEN_WATCH","1")=="0":
        return
    path=root/"logs/llm-usage.jsonl"
    f=path.open("rb")
    f.seek(0,2)
    previous=snapshot(root)
    history=set(previous)
    while True:
        while True:
            offset=f.tell()
            line=f.readline()
            if not line.endswith(b"\n"):
                f.seek(offset)
                break
            try:
                alert=bad(json.loads(line))
            except ValueError:
                alert=True
            if alert:
                print("WARN token UNKNOWN source=call offset=%d"%offset,file=sys.stderr,flush=True)
        current=snapshot(root)
        for p,sig in current.items():
            if p in history or previous.get(p)==sig:
                continue
            try:
                alert=bad(json.loads(p.read_bytes()),True)
            except (ValueError,OSError):
                current[p]=previous.get(p)
                continue
            if alert:
                print("WARN token UNKNOWN source=receipt inode=%d"%sig[0],file=sys.stderr,flush=True)
        previous=current
        if once:
            f.close()
            return
        st=path.stat()
        if st.st_ino!=os.fstat(f.fileno()).st_ino or st.st_size<f.tell():
            f.close()
            f=path.open("rb")
        time.sleep(1)

if __name__=="__main__":
    follow(Path.home()/".hermes","--check" in sys.argv)
