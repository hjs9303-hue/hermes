#!/usr/bin/env python3
"""0-token RSS harvester: YouTube / AI / invest / Busan-transit feeds.

Parses public RSS/Atom feeds only (no login, no LLM). New items (by URL
hash) are appended to a local JSONL inbox for later routing; --dry-run
parses and reports counts without writing anything.
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HOME = pathlib.Path.home()
STATE = HOME / ".hermes/state/rss_knowledge_harvester.json"
INBOX = HOME / ".hermes/state/rss_knowledge_inbox.jsonl"
YT_STATE = HOME / ".hermes/state/yt_rss_watch.json"
# 261221-YT-RSS1: 구독 489개 중 핵심 채널 화이트리스트(투자/공부/AI) 정본
CORE_CHANNELS = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/yt_watch_channels_core.json")
CORE_CATS = {"투자", "공부", "AI코딩", "AI"}
BRIDGE_PATH = HOME / ".hermes/scripts/knowledge_base/youtube_knowledge_bridge.py"
UA = {"User-Agent": "Mozilla/5.0 (compatible; Musewave rss-harvester/1.0)"}
ATOM = "{http://www.w3.org/2005/Atom}"


def _channel_id_cache(state_path=YT_STATE):
    try:
        data = json.loads(pathlib.Path(state_path).read_text(encoding="utf-8"))
        cache = data.get("channel_ids", {}) if isinstance(data, dict) else {}
        return cache if isinstance(cache, dict) else {}
    except Exception:
        return {}


def youtube_feed_url():
    """Reuse the channel_id cache built by yt_rss_watch.py (no re-resolve)."""
    for cid in _channel_id_cache().values():
        if isinstance(cid, str) and cid.strip():
            return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    return None


def youtube_feeds(core_path=CORE_CHANNELS, state_path=YT_STATE):
    """261221-YT-RSS1: 핵심 채널(투자/공부/AI) 전부의 공식 RSS 목록.

    채널 명단은 yt_watch_channels_core.json 화이트리스트만 쓰고(음악/일상
    제외), channel_id는 yt_rss_watch 캐시를 재사용한다(재탐색 0회).
    반환: [(카테고리, RSS주소, 채널명), ...]
    """
    try:
        channels = json.loads(pathlib.Path(core_path).read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(channels, list):
        return []
    cache = _channel_id_cache(state_path)
    rows, seen_cid = [], set()
    for ch in channels:
        if not isinstance(ch, dict) or ch.get("cat") not in CORE_CATS:
            continue
        cid = ch.get("channel_id") or cache.get(ch.get("url", ""))
        if not isinstance(cid, str) or not re.fullmatch(r"UC[\w-]{20,}", cid.strip()):
            continue
        cid = cid.strip()
        if cid in seen_cid:
            continue
        seen_cid.add(cid)
        rows.append((f"youtube:{ch['cat']}",
                     f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
                     str(ch.get("title", ""))))
    return rows


def yt_due(force=False, hour=None):
    """유튜브 감시는 기존 시간당 루틴 안에서 하루 2회만 돈다(새 타이머 금지)."""
    if force:
        return True
    try:
        hours = {int(x) for x in os.environ.get("YT_RSS_HOURS", "7,19").split(",") if x.strip()}
    except ValueError:
        hours = {7, 19}
    return (time.localtime().tm_hour if hour is None else hour) in hours


def yt_rss_sync_enabled():
    """롤백 스위치: YT_RSS_SYNC=1 일 때만 지식브리지로 넘긴다(기본 꺼짐)."""
    return os.environ.get("YT_RSS_SYNC", "0").strip() == "1"


def feeds(force_yt=False):
    gnews = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": "부산교통공사", "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
    rows = [
        ("ai", "https://news.hada.io/rss", ""),
        ("invest", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EKS11&region=US&lang=en-US", ""),
        ("bugyogong", gnews, ""),
    ]
    if yt_due(force_yt):
        rows = youtube_feeds() + rows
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
        title = link = published = video_id = ""
        for child in e:
            tag = child.tag.replace(ATOM, "")
            if tag == "videoId" or tag.endswith("}videoId"):
                video_id = (child.text or "").strip()
            elif tag == "title":
                title = (child.text or "").strip()
            elif tag == "link":
                link = (child.get("href") or child.text or "").strip()
            elif tag in ("pubDate", "published", "updated"):
                published = (child.text or "").strip()
        if title and link:
            if not video_id:
                m = re.search(r"[?&]v=([\w-]{6,})", link)
                video_id = m.group(1) if m else ""
            item = {"title": title, "url": link, "published": published}
            if video_id:
                item["video_id"] = video_id
            items.append(item)
        if len(items) >= limit:
            break
    return items



def fetch_transcript(video_id, cap=20000):
    """새 영상일 때만 자막을 가져온다(0토큰, youtube-transcript-api)."""
    from youtube_transcript_api import YouTubeTranscriptApi
    try:
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=["ko", "en"])
        text = " ".join(getattr(s, "text", "") or "" for s in fetched)
    except Exception:
        rows = YouTubeTranscriptApi.get_transcript(video_id, languages=["ko", "en"])
        text = " ".join(r.get("text", "") for r in rows)
    return text.strip()[:cap]


def _bridge_fn():
    if str(HOME / ".hermes") not in sys.path:
        sys.path.insert(0, str(HOME / ".hermes"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("youtube_knowledge_bridge", BRIDGE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.save_youtube_asset_to_knowledge


def sync_to_bridge(fresh, limit=None, bridge_fn=None, transcript_fn=None):
    """261221-YT-RSS1: 새 핵심채널 영상의 자막을 지식브리지에 분배한다.

    한 번에 최대 limit건(기본 3, 상한 10)만 넘겨 폭주를 막고, 실패해도
    인박스 기록은 남아 있어 영상이 사라지지 않는다.
    """
    if limit is None:
        try:
            limit = int(os.environ.get("YT_RSS_SYNC_LIMIT", "3"))
        except ValueError:
            limit = 3
    limit = max(0, min(limit, 10))
    items = [r for r in fresh
             if str(r.get("category", "")).startswith("youtube:") and r.get("video_id")][:limit]
    out = {"attempted": len(items), "ok": 0, "failed": 0, "skipped": 0}
    if not items:
        return out
    bridge_fn = bridge_fn or _bridge_fn()
    transcript_fn = transcript_fn or fetch_transcript
    for r in items:
        try:
            transcript = transcript_fn(r["video_id"])
            if len(transcript) < 50:
                out["skipped"] += 1
                continue
            res = bridge_fn(video_id=r["video_id"], url=r["url"], title=r["title"],
                            transcript_text=transcript, summary="",
                            tags=["youtube", r["category"].split(":", 1)[-1]],
                            source="yt_rss_sync")
            if isinstance(res, dict) and res.get("error"):
                out["failed"] += 1
            else:
                out["ok"] += 1
        except Exception:
            out["failed"] += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force-yt", action="store_true", help="시간 게이트 무시하고 유튜브 핵심채널도 확인")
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
    for category, url, channel in feeds(args.force_yt):
        feed_limit = min(args.limit, 3) if category.startswith("youtube:") else args.limit
        try:
            items = parse(fetch(url), feed_limit)
        except Exception as exc:
            agg = summary.setdefault(category, {"ok": True, "count": 0, "new": 0, "channels": 0, "first": ""})
            agg["channels"] += 1
            agg["failed_channels"] = agg.get("failed_channels", 0) + 1
            agg["error"] = type(exc).__name__
            continue
        new = [i for i in items
                if hashlib.sha256(i["url"].encode()).hexdigest() not in seen]
        agg = summary.setdefault(category, {"ok": True, "count": 0, "new": 0, "channels": 0, "first": ""})
        agg["count"] += len(items); agg["new"] += len(new); agg["channels"] += 1
        if not agg["first"] and items:
            agg["first"] = items[0]["title"][:80]
        for i in new:
            row = {"category": category, **i,
                   "hash": hashlib.sha256(i["url"].encode()).hexdigest()}
            if channel:
                row["channel"] = channel
            fresh.append(row)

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

    # 카테고리 판정: 채널 전부가 실패했을 때만 그 카테고리를 실패로 본다
    for v in summary.values():
        v["ok"] = v.get("failed_channels", 0) < max(v.get("channels", 1), 1) and v["count"] > 0
    sync_info = {"enabled": yt_rss_sync_enabled()}
    if sync_info["enabled"] and not args.dry_run:
        try:
            sync_info.update(sync_to_bridge(fresh))
        except Exception as exc:
            sync_info.update({"attempted": 0, "ok": 0, "failed": 1, "error": type(exc).__name__})
    print(json.dumps({"dry_run": args.dry_run, "feeds": summary,
                      "fresh": len(fresh), "yt_rss_sync": sync_info}, ensure_ascii=False))
    # 261220-1733B: 피드가 3개뿐이어도 있는 피드 전부 성공이면 성공이다
    feeds_ok = bool(summary) and all(v["ok"] for v in summary.values())
    sync_ok = not (sync_info["enabled"] and sync_info.get("attempted", 0) > 0
                   and sync_info.get("ok", 0) == 0 and sync_info.get("failed", 0) > 0)
    return 0 if feeds_ok and sync_ok else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
