#!/usr/bin/env python3
"""제안함 중 완료와 제목이 정확히 같거나 제안함 안 중복인 건을 취소로 마감 (0원).
유사 판정은 하지 않는다 — 오마감 방지. 기본 미리보기."""
import json, os, re, sys
ROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"
def norm(s):
    return re.sub(r'[^0-9a-z가-힣]', '', s.lower())
CACHE_PATH = "/home/fred9303/.hermes/state/proposal_dedup_title_cache.json"


def _load_title_cache():
    """261220-904: 완료 티켓 1250개를 매 15분마다 다시 읽던 것을 mtime·size 캐시로 줄인다."""
    try:
        with open(CACHE_PATH, encoding="utf-8") as fh:
            d = json.load(fh)
        return d.get("entries") or {}
    except Exception:
        return {}


def _save_title_cache(entries):
    try:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        tmp = CACHE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"entries": entries}, fh, ensure_ascii=False)
        os.replace(tmp, CACHE_PATH)
    except OSError:
        pass


def title_of(p, cache=None, fresh=None):
    key = str(p)
    if cache is not None:
        try:
            st = os.stat(p)
            sig = [int(st.st_mtime), st.st_size]
        except OSError:
            return ""
        ent = cache.get(key)
        if ent and ent.get("sig") == sig:
            if fresh is not None:
                fresh[key] = ent
            return ent.get("title") or ""
    else:
        sig = None
    try:
        t = open(p, encoding="utf-8", errors="ignore").read(3000)
    except OSError:
        return ""
    m = re.search(r'^title:\s*"?(.+?)"?\s*$', t, re.M)
    out = norm(m.group(1)) if m else ""
    if cache is not None and sig is not None:
        ent = {"sig": sig, "title": out}
        cache[key] = ent
        if fresh is not None:
            fresh[key] = ent
    return out
def main():
    _args = sys.argv[1:]
    _usage = "사용법: proposal_dedup_closer.py [--apply]  (무인자=미리보기, --apply 단독=취소로 마감)"
    if _args in (["-h"], ["--help"]):
        print(_usage); return 0
    if _args not in ([], ["--apply"]):
        print(_usage, file=sys.stderr); return 2
    apply = _args == ["--apply"]
    done_titles = set()
    done = os.path.join(ROOT, "완료")
    _tcache = _load_title_cache()
    _fresh = {}
    for base, _d, files in os.walk(done):
        for fn in files:
            if fn.endswith(".md"):
                tt = title_of(os.path.join(base, fn), _tcache, _fresh)
                if tt:
                    done_titles.add(tt)
    _save_title_cache(_fresh)
    prop, cancel = os.path.join(ROOT, "제안함"), os.path.join(ROOT, "취소")
    seen, closed = set(), 0
    for fn in sorted(os.listdir(prop)) if os.path.isdir(prop) else []:
        if not fn.endswith(".md"):
            continue
        p = os.path.join(prop, fn)
        tt = title_of(p)
        if not tt:
            continue
        if tt in done_titles or tt in seen:
            if os.path.exists(os.path.join(cancel, fn)):
                continue
            closed += 1
            if apply:
                with open(p, "a", encoding="utf-8") as f:
                    f.write("\n- proposal_dedup_closer: 완료 기반영 또는 제안함 중복으로 마감\n")
                __import__('queue_transition').move_and_mirror(p, os.path.join(cancel, fn))
        else:
            seen.add(tt)
    print("OK proposal_dedup_closer closed=%d apply=%s" % (closed, apply))
    return 0
if __name__ == "__main__":
    sys.exit(main())
