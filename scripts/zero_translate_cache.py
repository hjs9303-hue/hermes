#!/usr/bin/env python3
"""zero_translate_cache.py — 번역 결과 캐시 (같은 문장 재번역 금지, 토큰 0).

키 = sha256(정규화 텍스트 + '\n' + source_lang + '>' + target_lang) 앞 16자.
저장: ~/.hermes/state/translate_cache.json  {key: {"text": 원문앞, "out": 번역, "at": ts}}

쓰는 법
  zero_translate_cache.py get "<원문>" --to ko        # HIT면 번역문 출력 rc0, MISS면 rc1
  zero_translate_cache.py put "<원문>" "<번역>" --to ko
  zero_translate_cache.py getfile <파일> --to ko
  zero_translate_cache.py stats
"""
import argparse, hashlib, json, os, sys, time

STATE = os.path.join(os.path.expanduser("~"), ".hermes", "state", "translate_cache.json")


def _norm(t):
    return " ".join(t.split())


def _key(text, to, frm="auto"):
    return hashlib.sha256((_norm(text) + "\n" + frm + ">" + to).encode("utf-8")).hexdigest()[:16]


def _load():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(d):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=0)
    os.replace(tmp, STATE)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("get", "put"):
        p = sub.add_parser(name)
        p.add_argument("text")
        if name == "put":
            p.add_argument("out")
        p.add_argument("--to", default="ko")
        p.add_argument("--from", dest="frm", default="auto")
    p = sub.add_parser("getfile")
    p.add_argument("path")
    p.add_argument("--to", default="ko")
    p.add_argument("--from", dest="frm", default="auto")
    sub.add_parser("stats")
    a = ap.parse_args()
    d = _load()
    if a.cmd == "get":
        k = _key(a.text, a.to, a.frm)
        if k in d:
            print(d[k]["out"]); return 0
        print("MISS " + k, file=sys.stderr); return 1
    if a.cmd == "getfile":
        text = open(a.path, encoding="utf-8", errors="replace").read()
        k = _key(text, a.to, a.frm)
        if k in d:
            print(d[k]["out"]); return 0
        print("MISS " + k, file=sys.stderr); return 1
    if a.cmd == "put":
        k = _key(a.text, a.to, a.frm)
        d[k] = {"text": _norm(a.text)[:200], "out": a.out, "to": a.to, "at": time.time()}
        _save(d)
        print(json.dumps({"ok": True, "key": k, "entries": len(d)})); return 0
    if a.cmd == "stats":
        print(json.dumps({"entries": len(d), "path": STATE})); return 0
    return 2


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_translate_cache', 1, True)
    sys.exit(main())
