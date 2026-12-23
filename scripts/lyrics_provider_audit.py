#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lyrics_provider_audit.py — 가사 공급자 순서표·시도 기록 통계 (261217-GB06)

가사 캐시(/mnt/nas_10tb/music/cache/lyrics_cache.json)의 'providers' 시도 기록을 세어
어느 공급자가 실제로 곡을 가져왔는지, 어디서 넘어갔는지(why)를 표로 보여 준다.
네트워크 0 — 캐시만 읽는다. 가사 감사(app_deep_qa music 의 no_lyrics_count)에 이 숫자를
붙이면 '불일치 감소'를 같은 자리에서 잴 수 있다.

사용:
  python3 lyrics_provider_audit.py            # 요약
  python3 lyrics_provider_audit.py --json     # JSON
"""
import argparse, json, os, sys
from collections import Counter

CACHE = os.environ.get("LYR_CACHE_FILE") or "/mnt/nas_10tb/music/cache/lyrics_cache.json"
ORDER_FILE = os.environ.get("LYR_PROVIDER_ORDER_FILE") or "/mnt/nas_10tb/music/lyrics_provider_order.json"
DEFAULT_ORDER = ["lrclib-exact", "lrclib-search", "lyrics.ovh", "youtube-subs"]


def load():
    # 261220-449: 캐시가 없거나 깨지면 0곡 성공이 아니라 실패로 구분한다
    try:
        with open(CACHE, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, list) else None
    except Exception:
        return None


def order():
    try:
        with open(ORDER_FILE, encoding="utf-8") as fh:
            d = json.load(fh)
        lst = d.get("order") if isinstance(d, dict) else d
        if isinstance(lst, list) and lst:
            return [str(x) for x in lst if isinstance(x, str) and x.strip()] or list(DEFAULT_ORDER)
    except Exception:
        pass
    return list(DEFAULT_ORDER)


def _is_ok(v):
    # 261220-1738A: 문자열 false를 성공으로 세지 않는다
    return v is True or (isinstance(v,int) and not isinstance(v,bool) and v==1) or (isinstance(v,str) and v.strip().lower() in ('true','1','yes'))


def audit():
    d = load()
    if d is None:
        return {"ok": False, "cache": CACHE, "error": "가사 캐시를 불러오지 못했어요", "entries": 0, "skipped": 0,
                "order": order(), "sources": {}, "with_providers": 0, "first_ok": {}, "why": {}}
    src = Counter()
    why = Counter()
    won = Counter()
    first_ok = Counter()
    traced = 0
    withprov = 0
    skipped = 0
    for e in d:
        if not isinstance(e, dict):
            skipped += 1
            continue
        dd = e.get("data")
        if not isinstance(dd, dict):
            dd = {}
        s = str(dd.get("source") or "").strip() or "(none)"
        src[s] += 1
        provs = dd.get("providers")
        if not isinstance(provs, list):
            provs = []
        if provs:
            withprov += 1
            for i, t in enumerate(provs):
                if not isinstance(t, dict):
                    continue
                p = str(t.get("p") or "")
                ok = _is_ok(t.get("ok")) and bool(p.strip())
                if ok:
                    first_ok[p] += 1
                    break
                why[str(t.get("why") or "miss")] += 1
            if dd.get("source"):
                won[str(dd.get("source"))] += 1
    # 261220-1738A: 빈 캐시·전부 깨진 항목은 감사 성공이 아니다
    if not d or skipped >= len(d):
        return {"ok": False, "cache": CACHE, "error": "가사 캐시가 비었거나 전부 깨졌어요", "entries": len(d), "skipped": skipped,
                "order": order(), "sources": dict(src.most_common()), "with_providers": withprov, "first_ok": {}, "why": {}}
    return {
        "ok": True,
        "cache": CACHE,
        "entries": len(d),
        "skipped": skipped,
        "order": order(),
        "sources": dict(src.most_common()),
        "with_providers": withprov,
        "first_ok": dict(first_ok.most_common()),
        "why": dict(why.most_common()),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = audit()
    if not r.get("ok"):
        if a.json:
            print(json.dumps(r, ensure_ascii=False))
        else:
            print("가사 공급자 감사 실패:", r.get("error"))
        return 1
    if a.json:
        print(json.dumps(r, ensure_ascii=False)); return 0
    print("가사 공급자 감사 — 캐시 %d곡 · 시도기록 있음 %d곡" % (r["entries"], r["with_providers"]))
    print("순서표:", " → ".join(r["order"]))
    print("출처:", json.dumps(r["sources"], ensure_ascii=False))
    print("첫 성공 공급자:", json.dumps(r["first_ok"], ensure_ascii=False))
    print("넘어간 이유:", json.dumps(r["why"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
