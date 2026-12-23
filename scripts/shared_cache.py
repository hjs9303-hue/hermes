#!/usr/bin/env python3
import argparse, hashlib, json, pathlib, time
DIR = pathlib.Path("/mnt/nas_10tb/hermes/shared_cache/summaries")
DIR.mkdir(parents=True, exist_ok=True)
def key_path(k): return DIR / (hashlib.sha256(k.encode()).hexdigest()[:24] + ".json")
def main():
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["get", "set"])
    ap.add_argument("key")
    ap.add_argument("--val", default="")
    ap.add_argument("--source", default="pickle")
    args = ap.parse_args()
    p = key_path(args.key)
    if args.action == "get":
        if p.exists(): print(p.read_text(encoding="utf-8")); return 0
        print(json.dumps({"hit": False})); return 1
    data = {"hit": True, "key": args.key, "source": args.source, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "val": args.val}
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "path": str(p)}))
if __name__ == "__main__": main()
