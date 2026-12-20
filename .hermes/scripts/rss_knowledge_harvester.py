#!/usr/bin/env python3
"""0-token RSS harvester: YouTube / AI / invest / Busan-transit feeds.

Parses public RSS/Atom feeds only (no login, no LLM). New items (by URL
hash) are appended to a local JSONL inbox for later routing; --dry-run
parses and reports counts without writing anything.
"""
import argparse
import hashlib
import json
import pathlib
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HOME = pathlib.Path.home()
STATE = HOME / ".hermes/state/rss_knowledge_harvester.json"
INBOX = HOME / ".hermes/state/rss_knowledge_inbox.jsonl"
YT_STATE = HOME / ".hermes/state/yt_rss_watch.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; Musewave rss-harvester/1.0)"}
ATOM = "{http://www.w3.org/2005/Atom}"


def youtube_feed_url():
    """Reuse the channel_id cache built by yt_rss_watch.py (no re-resolve)."""
    try:
        data = json.loads(YT_STATE.read_text(encoding="utf-8"))
        cache = data.get("channel_ids", {}) if isinstance(data, dict) else {}
        if not isinstance(cache, dict):
            return None
        for cid in cache.values():
            if isinstance(cid, str) and cid.strip():
                return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    except Exception:
        pass
    return None


def feeds():
    gnews = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": "부산교통공사", "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
    rows = [
        ("ai", "https://news.hada.io/rss"),
        ("invest", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EKS11&region=US&lang=en-US"),
        ("bugyogong", gnews),
    ]
    yt = youtube_feed_url()
    if yt:
        rows.insert(0, ("youtube", yt))
    return rows


def fetch(url, timeout=20):
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # retry transient feed failures
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise last


def _valid_limit(limit):
    return isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= 50


def load_seen():
    # 261220-1733B: 깨진 seen을 빈 값으로 초기화해 중복 수집·덮어쓰지 않는다
    if not STATE.exists():
        return set()
    data = json.loads(STATE.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("seen"), list) \
            or not all(isinstance(x, str) for x in data["seen"]):
        raise ValueError("seen 상태파일 모양이 깨졌어요")
    return set(data["seen"])


def parse(data, limit):
    if not _valid_limit(limit):
        raise ValueError("limit은 1~50 정수여야 합니다")
    root = ET.fromstring(data)
    items = []
    for e in root.iter():
        if e.tag not in ("item", ATOM + "entry"):
            continue
        title = link = published = ""
        for child in e:
            tag = child.tag.replace(ATOM, "")
            if tag == "title":
                title = (child.text or "").strip()
            elif tag == "link":
                link = (child.get("href") or child.text or "").strip()
            elif tag in ("pubDate", "published", "updated"):
                published = (child.text or "").strip()
        if title and link:
            items.append({"title": title, "url": link, "published": published})
        if len(items) >= limit:
            break
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    def _limit(v):
        try:
            n = int(v)
        except ValueError:
            raise argparse.ArgumentTypeError("--limit은 숫자여야 합니다")
        if not _valid_limit(n):
            raise argparse.ArgumentTypeError("--limit은 1~50 사이여야 합니다")
        return n
    ap.add_argument("--limit", type=_limit, default=10)
    args = ap.parse_args()

    try:
        seen = load_seen()
    except Exception as exc:
        print(json.dumps({"dry_run": args.dry_run, "ok": False,
                          "error": f"seen 상태파일 깨짐, 수집하지 않음: {exc}"},
                         ensure_ascii=False))
        return 1

    summary, fresh = {}, []
    for category, url in feeds():
        try:
            items = parse(fetch(url), args.limit)
        except Exception as exc:
            summary[category] = {"ok": False, "error": type(exc).__name__, "count": 0}
            continue
        new = [i for i in items
                if hashlib.sha256(i["url"].encode()).hexdigest() not in seen]
        summary[category] = {"ok": True, "count": len(items), "new": len(new),
                             "first": items[0]["title"][:80] if items else ""}
        for i in new:
            fresh.append({"category": category, **i,
                          "hash": hashlib.sha256(i["url"].encode()).hexdigest()})

    if not args.dry_run and fresh:
        INBOX.parent.mkdir(parents=True, exist_ok=True)
        with INBOX.open("a", encoding="utf-8") as fh:
            for row in fresh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        seen.update(r["hash"] for r in fresh)
        tmp = STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"seen": sorted(seen)[-5000:]},
                                   ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE)

    print(json.dumps({"dry_run": args.dry_run, "feeds": summary,
                      "fresh": len(fresh)}, ensure_ascii=False))
    # 261220-1733B: 피드가 3개뿐이어도 있는 피드 전부 성공이면 성공이다
    return 0 if summary and all(v["ok"] and v["count"] > 0 for v in summary.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
