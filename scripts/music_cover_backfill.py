#!/usr/bin/env python3
"""261223-MUSIC-014: 차트 캐시 JSON 의 빈 앨범커버(img="")를 iTunes Search API 로 채운다.
- 대상: data/music_chart*.json 중 img/thumb/cover 가 빈 항목
- 결과: img 필드에 artworkUrl100 -> 600x600bb 주소. 멱등(이미 img 있으면 건너뜀)
- 안전: 각 파일은 임시파일→os.replace 로 원자적 교체. --dry-run 지원.
- 병렬 8워커 + 캐시(/tmp/music_cover_cache.json)로 재실행 빠르게.
"""
import json, glob, os, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

DATA = "/home/fred9303/.hermes/services/runtime/dashboard/data"
LOG = "/tmp/music_cover_backfill.log"
CACHE = "/tmp/music_cover_cache.json"

def log(msg):
    try:
        with open(LOG, "a") as f:
            f.write(time.strftime("[%H:%M:%S] ") + msg + "\n")
    except Exception:
        pass

def load_cache():
    try:
        with open(CACHE) as f:
            return json.load(f)
    except Exception:
        return {}

def itunes_cover(title, artist):
    q = (title + " " + artist).strip()
    if not q:
        return ""
    url = "https://itunes.apple.com/search?" + urllib.parse.urlencode(
        {"term": q, "entity": "song", "limit": 1})
    for _ in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "MuseWave/1.0"})
            with urllib.request.urlopen(req, timeout=12) as r:
                d = json.loads(r.read())
            res = d.get("results") or []
            art = (res[0].get("artworkUrl100") or "").strip() if res else ""
            return art.replace("100x100bb", "600x600bb") if art else ""
        except Exception:
            time.sleep(1.0)
    return ""

def main():
    dry = "--dry-run" in sys.argv
    files = sorted(glob.glob(os.path.join(DATA, "music_chart*.json")))
    cache = load_cache()
    tasks = []   # (fp_index, item, title, artist, key)
    docs = []
    for fp in files:
        try:
            with open(fp) as f:
                d = json.load(f)
        except Exception as e:
            log("skip %s (%s)" % (os.path.basename(fp), e))
            continue
        docs.append((fp, d))
        items = d.get("items")
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            if (it.get("img") or it.get("thumb") or it.get("cover") or "").strip():
                continue
            t = (it.get("title") or "").strip()
            a = (it.get("artist") or "").strip()
            if not t:
                continue
            key = t + "|" + a
            tasks.append((len(docs) - 1, it, t, a, key))
    todo = [x for x in tasks if not cache.get(x[4])]
    log("start tasks=%d cached=%d todo=%d dry=%s" % (len(tasks), len(tasks) - len(todo), len(todo), dry))

    def work(x):
        return x[4], itunes_cover(x[2], x[3])

    with ThreadPoolExecutor(max_workers=8) as ex:
        for i, (k, v) in enumerate(ex.map(work, todo)):
            if v:
                cache[k] = v
            else:
                cache[k] = ""
            if i % 100 == 0:
                log("progress %d/%d" % (i, len(todo)))

    try:
        with open(CACHE, "w") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception:
        pass

    fixed = 0
    miss = 0
    touched = set()
    for di, it, t, a, key in tasks:
        miss += 1
        v = cache.get(key) or ""
        if v:
            if not dry:
                it["img"] = v
                touched.add(di)
            fixed += 1

    if not dry:
        for di in touched:
            fp, d = docs[di]
            tmp = fp + ".tmp"
            with open(tmp, "w") as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(tmp, fp)

    log("DONE total_miss=%d fixed=%d files_touched=%d%s" % (miss, fixed, len(touched), " (dry)" if dry else ""))
    print("total_miss=%d fixed=%d files_touched=%d" % (miss, fixed, len(touched)))

if __name__ == "__main__":
    main()
