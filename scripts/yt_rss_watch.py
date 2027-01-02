#!/usr/bin/env python3
"""0-token YouTube channel watcher: handle -> channel_id -> RSS -> transcript/digest.

Reads the shared core channel list, caches resolved UC channel ids and seen
video ids in a small state file, and prints one JSON summary.  It never prints
credentials.  Transcript collection uses youtube-transcript-api when asked;
--digest delegates to the existing yt_digest.py entry point.
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

_DURATION_MAX = 25
DEFAULT_CHANNELS = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/yt_watch_channels_core.json"
DEFAULT_STATE = str(pathlib.Path.home() / ".hermes/state/yt_rss_watch.json")
DIGEST = str(pathlib.Path.home() / ".hermes/scripts/yt_digest.py")
DEFAULT_DATA_OUT = str(pathlib.Path.home() / ".hermes/services/runtime/dashboard/data/yt_rss_watch.json")
DIGEST_LAST = str(pathlib.Path.home() / ".hermes/services/runtime/dashboard/data/yt_digest_daily_last.json")
UA = {"User-Agent": "Mozilla/5.0 (compatible; Musewave yt-rss-watch/1.0)"}
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
    "media": "http://search.yahoo.com/mrss/",
}


def _safe_url(u):
    sp = urllib.parse.urlsplit(u)
    path = urllib.parse.quote(urllib.parse.unquote(sp.path), safe='/@:%._-')
    query = urllib.parse.quote(urllib.parse.unquote(sp.query), safe='=&+%._-')
    return urllib.parse.urlunsplit((sp.scheme, sp.netloc, path, query, sp.fragment))

def fetch(url, timeout=20):
    url = _safe_url(url)
    last = None
    for attempt in range(4):
        req = urllib.request.Request(url, headers=UA)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise last


def load_json(path, default):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default


def write_data_out(path, payload):
    """JSON 유효성 검증 후 임시파일->replace 로 원자적 적재. 앱이 반쯤 쓴 파일을 읽지 않게 한다."""
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    json.loads(text)  # 검증: 여기서 깨지면 아무것도 쓰지 않는다
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)
    return str(p)


def save_state(path, state):
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


def resolve_channel_id(channel, cache):
    url = channel.get("url", "")
    if channel.get("channel_id"):
        return channel["channel_id"]
    if url in cache:
        return cache[url]
    m = re.search(r"/channel/(UC[\w-]{20,})", url)
    if m:
        cache[url] = m.group(1)
        return cache[url]
    html = fetch(url).decode("utf-8", "ignore")
    ids = re.findall(r'"(?:channelId|externalId)":"(UC[\w-]{20,})"', html)
    if not ids:
        raise ValueError("channel_id not found")
    cache[url] = ids[0]
    return ids[0]


YTDLP = "/home/fred9303/.hermes/hermes-agent/.venv/bin/yt-dlp"


def fetch_duration_sec(video_id, timeout=15):
    """yt-dlp 으로 영상 길이를 읽는다. 실패하면 None (필터는 길이 미확인=통과)."""
    try:
        p = subprocess.run(
            [YTDLP, "--skip-download", "--no-warnings", "--print", "%(duration)s",
             f"https://www.youtube.com/watch?v={video_id}"],
            capture_output=True, text=True, timeout=timeout)
        for ln in reversed((p.stdout or "").strip().splitlines()):
            ln = ln.strip()
            if ln.isdigit():
                return int(ln)
    except Exception:
        return None
    return None


def rss_entries(channel_id, limit):
    url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    root = ET.fromstring(fetch(url))
    entries = []
    for e in root.findall("atom:entry", NS)[:limit]:
        vid = (e.findtext("yt:videoId", default="", namespaces=NS) or "").strip()
        if not vid:
            continue
        entries.append({
            "video_id": vid,
            "title": (e.findtext("atom:title", default="", namespaces=NS) or "").strip(),
            "published": (e.findtext("atom:published", default="", namespaces=NS) or "").strip(),
            "url": f"https://www.youtube.com/watch?v={vid}",
        })
    return entries


def transcript_chars(video_id):
    """Return transcript length via youtube-transcript-api, or raise."""
    from youtube_transcript_api import YouTubeTranscriptApi
    try:  # newer API
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=["ko", "en"])
        return sum(len(getattr(s, "text", "") or "") for s in fetched)
    except Exception:
        rows = YouTubeTranscriptApi.get_transcript(video_id, languages=["ko", "en"])
        return sum(len(r.get("text", "")) for r in rows)


def run_digest(url, raw_only):
    cmd = [sys.executable, DIGEST, url]
    if raw_only:
        cmd.append("--raw-only")
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    try:
        data = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except Exception:
        data = {}
    return {
        "ok": bool(data.get("ok")),
        "chars": data.get("chars"),
        "error": data.get("error") or (p.stderr.strip()[-200:] if p.returncode else None),
        "summary": (data.get("summary") or "")[:1000] or None,
    }


def main():
    ap = argparse.ArgumentParser(description="Watch core YouTube channels via RSS (0 agent tokens)")
    ap.add_argument("--channels", default=DEFAULT_CHANNELS)
    ap.add_argument("--state", default=DEFAULT_STATE)
    ap.add_argument("--no-duration", action="store_true", help="yt-dlp 길이 보강 건너뛰기")
    ap.add_argument("--limit-channels", type=int, default=0, help="0 = all")
    ap.add_argument("--limit-videos", type=int, default=3, help="RSS entries per channel")
    ap.add_argument("--init", action="store_true", help="mark current entries seen, collect nothing")
    ap.add_argument("--transcript-limit", type=int, default=0, help="fetch transcripts for N new videos")
    ap.add_argument("--digest-limit", type=int, default=0, help="run yt_digest.py for N new videos")
    ap.add_argument("--digest-raw-only", action="store_true", help="digest step returns raw transcript stats only")
    ap.add_argument("--dry-run", action="store_true", help="do not save state")
    ap.add_argument("--delay", type=float, default=0.35, help="pause between channels (RSS rate guard)")
    ap.add_argument("--data-out", default=DEFAULT_DATA_OUT, help="dashboard data/ 로 결과 JSON 적재 경로 (빈 값이면 적재 안 함)")
    args = ap.parse_args()

    channels = load_json(args.channels, [])
    if args.limit_channels:
        channels = channels[:args.limit_channels]
    state = load_json(args.state, {})
    cache = state.setdefault("channel_ids", {})
    seen_order = list(state.get("seen_video_ids", []))
    seen = set(seen_order)
    _yt_rss_fix = os.environ.get("YT_RSS_FIX_V1", "1") != "0"
    _digest_ok_ids = set()
    if _yt_rss_fix:
        _dl = load_json(DIGEST_LAST, {})
        for _it in (_dl.get("items") or []):
            if isinstance(_it, dict) and _it.get("video_id"):
                _digest_ok_ids.add(_it["video_id"])

    checked = resolved = failed = 0
    new_videos, errors = [], []
    for idx, ch in enumerate(channels):
        if idx and args.delay:
            time.sleep(args.delay)
        checked += 1
        try:
            cid = resolve_channel_id(ch, cache)
            resolved += 1
            for entry in rss_entries(cid, args.limit_videos):
                if entry["video_id"] in seen or (_yt_rss_fix and entry["video_id"] in _digest_ok_ids):
                    continue
                seen.add(entry["video_id"])
                seen_order.append(entry["video_id"])
                if not args.init:
                    entry["channel"] = ch.get("title", "")
                    entry["cat"] = ch.get("cat", "")
                    entry["channel_id"] = cid
                    new_videos.append(entry)
        except Exception as exc:  # one bad channel must not stop the watch
            failed += 1
            errors.append({"channel": ch.get("title", ""), "error": f"{type(exc).__name__}: {exc}"[:200]})

    # ── 길이 보강(261221-YT-CURATION2 결함1): RSS 에 duration 이 없어 Gate 1 이 안 걸림 ──
    duration_enriched = 0
    if new_videos and not getattr(args, "no_duration", False):
        for _v in new_videos[:_DURATION_MAX]:
            if _v.get("duration_sec") is not None:
                continue
            _d = fetch_duration_sec(_v["video_id"])
            if _d is not None:
                _v["duration_sec"] = _d
                duration_enriched += 1

    # ── 0토큰 잡음 필터 (YT_CURATION_V2, 261221-YT-CURATION2) ──
    filter_dropped = []
    if new_videos:
        try:
            import importlib.util as _ilu
            _fp = str(pathlib.Path(__file__).with_name("yt_signal_filter.py"))
            _spec = _ilu.spec_from_file_location("yt_signal_filter", _fp)
            _ysf = _ilu.module_from_spec(_spec)
            _spec.loader.exec_module(_ysf)
            ch_map = {c.get("title", ""): c for c in channels}
            fstate = _ysf.FilterState()
            new_videos, filter_dropped = _ysf.filter_videos(new_videos, ch_map, None, None, fstate)
        except Exception as exc:
            filter_dropped = [{"reason": f"FILTER_ERROR: {type(exc).__name__}: {exc}"[:200]}]

    for item in new_videos[:args.transcript_limit]:
        try:
            item["transcript_chars"] = transcript_chars(item["video_id"])
        except Exception as exc:
            item["transcript_error"] = f"{type(exc).__name__}: {exc}"[:200]
    for item in new_videos[:args.digest_limit]:
        try:
            item["digest"] = run_digest(item["url"], args.digest_raw_only)
        except Exception as exc:
            item["digest"] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]}

    if _yt_rss_fix:
        # YT_RSS_FIX_V2: 요약 성공(yt_digest_daily_last.json items) 뒤에만 seen 기록.
        # 실패·하루 10편 초과분은 seen 에 넣지 않아 다음 회차에 다시 요약 후보로 남긴다.
        _new_ids = {item.get("video_id") for item in new_videos if item.get("video_id")}
        # 채널 일일 상한(DROP_DAILY_CAP)으로 오늘 못 담은 영상도 seen 에 넣지 않는다(내일 재시도)
        _cap_dropped = {d.get("video_id") for d in (filter_dropped or [])
                        if isinstance(d, dict) and str(d.get("reason", "")).startswith("DROP_DAILY_CAP") and d.get("video_id")}
        _keep = []
        _used = set()
        for _vid in seen_order:
            if _vid in _used:
                continue
            if _vid in _new_ids and _vid not in _digest_ok_ids:
                continue
            if _vid in _cap_dropped:
                continue
            _used.add(_vid)
            _keep.append(_vid)
        for _vid in sorted(_digest_ok_ids):
            if _vid not in _used:
                _used.add(_vid)
                _keep.append(_vid)
        state["seen_video_ids"] = _keep[-5000:]
    else:
        state["seen_video_ids"] = sorted(seen)[-5000:]
    if not args.dry_run:
        save_state(args.state, state)
    out = {
        "ok": checked > 0 and failed < checked,
        "channels_checked": checked,
        "channels_resolved": resolved,
        "channels_failed": failed,
        "new_count": len(new_videos),
        "filter_dropped_count": len(filter_dropped),
        "duration_enriched": duration_enriched,
        "filter_dropped": filter_dropped[:20],
        "new_videos": new_videos,
        "errors": errors[:10],
        "state": args.state,
        "init": args.init,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    if args.data_out and not args.dry_run:
        try:
            out["data_out"] = write_data_out(args.data_out, out)
        except Exception as exc:
            out["data_out"] = None
            out["data_out_error"] = f"{type(exc).__name__}: {exc}"[:200]
    if not args.dry_run:
        try:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            from kv_state import record_collector_heartbeat
            yt_fetched = len(new_videos) + len(filter_dropped)
            yt_err = errors[0]["error"] if (failed >= checked and errors) else None
            record_collector_heartbeat("youtube", yt_fetched, error=yt_err)
        except Exception:
            pass
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 2


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
