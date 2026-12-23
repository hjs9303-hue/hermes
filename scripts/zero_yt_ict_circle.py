#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""유튜브 @ict_circle 전 영상 목록·대본 0토큰 수집 (티켓 261221-YT-ICT1)

- YT_ICT_V1=0 이면 아무것도 하지 않는다(OFF 플래그).
- loadavg >= 12.0 이면 건너뛴다.
- 영상 목록은 yt-dlp --flat-playlist (0토큰), 대본은 youtube-transcript-api (0토큰).
- 멱등: 이미 대본 md 가 있는 영상 ID 는 건너뛴다.
- 한 번 부를 때 시간 예산(--budget 초)만큼만 받고 끝난다(exec 60초 상한 회피).

사용:
  python3 zero_yt_ict_circle.py list
  python3 zero_yt_ict_circle.py fetch --budget 45
  python3 zero_yt_ict_circle.py index
  python3 zero_yt_ict_circle.py status
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

CHANNEL = "https://www.youtube.com/@ict_circle/videos"
BASE = "/mnt/nas_10tb/hermes/02_투자_자산/투자자료"
RAW = os.path.join(BASE, "01_원본_자료", "유튜브_ict_circle")
META = os.path.join(RAW, "_index")
DOCS = os.path.join(BASE, "02_소화_텍스트", "external_feeds", "ict_circle")
INDEX = os.path.join(DOCS, "00_ict_circle_전영상_목록_및_개념색인.md")
VIDEOS = os.path.join(META, "videos.json")
STATE = os.path.join(META, "state.json")
YTDLP = "/home/fred9303/.hermes/hermes-agent/.venv/bin/yt-dlp"
KST = timezone(timedelta(hours=9))
LOAD_GATE = 12.0

CONCEPTS = {
    "FVG": ["fvg", "fair value gap", "페어밸류갭", "imbalance", "임밸런스"],
    "Order Block": ["order block", "오더블록", "오더 블록", "ob"],
    "Liquidity": ["liquidity", "유동성", "stop hunt", "스탑헌트", "liquidity sweep"],
    "BOS/MSS": ["bos", "break of structure", "mss", "market structure shift", "choch", "구조 전환"],
    "Premium/Discount": ["premium", "discount", "프리미엄", "디스카운트"],
    "Supply/Demand": ["supply", "demand", "공급", "수요", "supply zone", "demand zone"],
    "Killzone/Session": ["killzone", "킬존", "session", "세션", "런던", "뉴욕"],
    "Risk/Reward": ["risk reward", "손익비", "rr", "risk management", "리스크"],
    "Support/Resistance": ["support", "resistance", "지지", "저항"],
    "Trend": ["trend", "추세", "dow theory", "다우이론"],
    "Candle": ["candle", "캔들", "candlestick", "pin bar", "핀바"],
    "Volume": ["volume", "거래량", "vwap"],
    "Backtest": ["backtest", "백테스트", "검증"],
}


def now_kst():
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M:%S")


def log(msg):
    print("[%s] %s" % (now_kst(), msg), flush=True)


def off_flag():
    return os.environ.get("YT_ICT_V1", "1") == "0"


def loadavg_gate():
    try:
        la = os.getloadavg()[0]
    except OSError:
        return True, 0.0
    return la < LOAD_GATE, la


def ensure_dirs():
    for d in (RAW, META, DOCS):
        os.makedirs(d, exist_ok=True)


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def safe_name(text, limit=60):
    text = re.sub(r"[\\/:*?\"<>|#\[\]]+", " ", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit].strip() or "untitled"


def cmd_list(args):
    ensure_dirs()
    cp = subprocess.run(
        [YTDLP, "--no-update", "--flat-playlist",
         "--print", "%(id)s\t%(title)s\t%(duration)s", CHANNEL],
        capture_output=True, text=True, timeout=180,
    )
    if cp.returncode != 0:
        log("yt-dlp 실패 rc=%s %s" % (cp.returncode, (cp.stderr or "")[-300:]))
        return 1
    rows = []
    for line in cp.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 2 or not parts[0].strip():
            continue
        vid = parts[0].strip()
        title = parts[1].strip()
        try:
            dur = int(float(parts[2])) if len(parts) > 2 and parts[2] not in ("NA", "") else None
        except ValueError:
            dur = None
        rows.append({"id": vid, "title": title, "duration": dur,
                     "url": "https://www.youtube.com/watch?v=" + vid})
    prev = read_json(VIDEOS, {})
    old = {v["id"]: v for v in prev.get("videos", [])}
    for r in rows:
        if r["id"] in old and old[r["id"]].get("upload_date"):
            r["upload_date"] = old[r["id"]]["upload_date"]
    write_json(VIDEOS, {"channel": CHANNEL, "fetched_at": now_kst(),
                        "count": len(rows), "videos": rows})
    log("목록 %d건 저장 → %s" % (len(rows), VIDEOS))
    return 0


def vtt_to_lines(path):
    """yt-dlp 가 받은 .vtt 를 [{t, text}] 로 바꾼다(중복 줄 제거)."""
    out = []
    seen = set()
    stamp = re.compile(r"^(\d{2}):(\d{2}):(\d{2})\.(\d{3})\s*-->")
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            raw = f.read().splitlines()
    except OSError:
        return out
    cur = None
    for line in raw:
        m = stamp.match(line.strip())
        if m:
            cur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            continue
        s = line.strip()
        if not s or s.startswith("WEBVTT") or s.startswith("Kind:") or s.startswith("Language:"):
            continue
        if s.isdigit() and cur is not None:
            continue
        s = re.sub(r"<[^>]+>", "", s).replace("&nbsp;", " ").strip()
        if not s or cur is None:
            continue
        if s in seen:
            continue
        seen.add(s)
        out.append({"t": cur, "text": s})
    return out


def fetch_via_ytdlp(vid, workdir):
    """자막 API 가 IP 차단일 때 yt-dlp 로 자막 파일을 받아 대본을 만든다."""
    subprocess.run([YTDLP, "--no-update", "--skip-download", "--write-auto-subs",
                    "--write-subs", "--sub-langs", "ko.*,en.*", "--sub-format", "vtt",
                    "-o", "%(id)s.%(ext)s",
                    "https://www.youtube.com/watch?v=" + vid],
                   cwd=workdir, capture_output=True, text=True, timeout=120)
    for name in sorted(os.listdir(workdir)):
        if name.startswith(vid) and name.endswith(".vtt"):
            lines = vtt_to_lines(os.path.join(workdir, name))
            if lines:
                lang = "ko-ytdlp" if ".ko" in name else "en-ytdlp"
                return lines, lang
    raise RuntimeError("yt-dlp 자막 없음")


def fetch_transcript(vid):
    from youtube_transcript_api import YouTubeTranscriptApi
    api = YouTubeTranscriptApi()
    try:
        tr = api.fetch(vid, languages=["ko", "en"])
        return [{"t": s.start, "text": s.text} for s in tr], "ko/en"
    except Exception as first:
        try:
            tl = api.list(vid)
            gen = None
            for t in tl:
                if gen is None or t.is_generated:
                    gen = t
                    if not t.is_generated:
                        break
            if gen is None:
                raise first
            data = gen.fetch()
            return [{"t": s.start, "text": s.text} for s in data], (gen.language_code or "auto")
        except Exception:
            raise first


def md_for(video, lines, lang):
    dur = video.get("duration")
    durs = "%d:%02d" % (dur // 60, dur % 60) if dur else "-"
    head = [
        "---",
        'id: "%s"' % video["id"],
        'title: "%s"' % video["title"].replace('"', "'"),
        'url: "%s"' % video["url"],
        'duration: "%s"' % durs,
        'transcript_lang: "%s"' % lang,
        'fetched_at: "%s"' % now_kst(),
        'source: "youtube @ict_circle (0토큰 수집)"',
        "---",
        "",
        "# %s" % video["title"],
        "",
        "- 영상: %s" % video["url"],
        "- 길이: %s · 자막: %s" % (durs, lang),
        "",
        "## 대본",
        "",
    ]
    body = []
    for s in lines:
        sec = int(s["t"])
        text = re.sub(r"\s+", " ", s["text"]).strip()
        if text:
            body.append("[%02d:%02d] %s" % (sec // 60, sec % 60, text))
    return "\n".join(head + body) + "\n"


def cmd_fetch(args):
    ensure_dirs()
    data = read_json(VIDEOS, {})
    videos = data.get("videos", [])
    if not videos:
        log("목록이 비었습니다. 먼저 list 를 돌리세요.")
        return 2
    state = read_json(STATE, {})
    ok, la = loadavg_gate()
    if not ok and not args.force:
        log("부하 게이트: loadavg %.2f >= %.1f → 건너뜀" % (la, LOAD_GATE))
        return 0
    started = time.time()
    done = skipped = failed = 0
    workdir = os.path.join(META, "_subs")
    os.makedirs(workdir, exist_ok=True)
    blocked_api = False
    for v in videos:
        if args.limit and done >= args.limit:
            break
        if time.time() - started > args.budget:
            log("시간 예산 %.0fs 소진 → 이번 회차 종료" % args.budget)
            break
        vid = v["id"]
        st = state.get(vid, {})
        if st.get("status") == "ok" and st.get("md") and os.path.exists(st["md"]):
            skipped += 1
            continue
        lines = lang = None
        if not blocked_api:
            try:
                lines, lang = fetch_transcript(vid)
            except Exception as e:
                name = type(e).__name__
                if name in ("RequestBlocked", "IpBlocked", "PoTokenRequired"):
                    log("자막 API 차단(%s) → yt-dlp 자막 경로로 전환" % name)
                    blocked_api = True
                elif name in ("NoTranscriptFound", "TranscriptsDisabled", "VideoUnavailable"):
                    state[vid] = {"status": "no_transcript",
                                  "error": name, "checked_at": now_kst()}
                    write_json(STATE, state)
                    failed += 1
                    log("자막없음 %s %s" % (vid, v["title"][:40]))
                    continue
                else:
                    state[vid] = {"status": "error", "error": name + ": " + str(e)[:160],
                                  "checked_at": now_kst()}
                    write_json(STATE, state)
                    failed += 1
                    log("실패 %s (%s)" % (vid, name))
                    continue
        if lines is None:
            for f in os.listdir(workdir):
                if f.startswith(vid):
                    os.remove(os.path.join(workdir, f))
            try:
                lines, lang = fetch_via_ytdlp(vid, workdir)
            except Exception as e:
                name = type(e).__name__
                state[vid] = {"status": "error", "error": "ytdlp: " + name + ": " + str(e)[:140],
                              "checked_at": now_kst()}
                write_json(STATE, state)
                failed += 1
                log("실패(yt-dlp) %s %s" % (vid, name))
                continue
        fname = "%s_%s.md" % (vid, safe_name(v["title"]))
        path = os.path.join(DOCS, fname)
        with open(path, "w", encoding="utf-8") as f:
            f.write(md_for(v, lines, lang))
        with open(os.path.join(RAW, vid + ".json"), "w", encoding="utf-8") as f:
            json.dump({"id": vid, "title": v["title"], "lang": lang,
                       "lines": lines}, f, ensure_ascii=False)
        state[vid] = {"status": "ok", "md": path, "lines": len(lines),
                      "lang": lang, "fetched_at": now_kst()}
        write_json(STATE, state)
        done += 1
        log("저장 %s %d줄 (%s) %s" % (vid, len(lines), lang, v["title"][:40]))
        time.sleep(0.3)
    total_ok = sum(1 for s in state.values() if s.get("status") == "ok")
    log("이번 회차 신규 %d · 기존 %d · 실패 %d / 전체 %d 중 대본 %d" % (
        done, skipped, failed, len(videos), total_ok))
    return 0


def cmd_index(args):
    ensure_dirs()
    data = read_json(VIDEOS, {})
    videos = data.get("videos", [])
    state = read_json(STATE, {})
    lines = ["# @ict_circle 전 영상 목록 · 개념 색인", "",
             "- 채널: https://youtube.com/@ict_circle",
             "- 목록 기준: %s (yt-dlp flat-playlist)" % data.get("fetched_at", "-"),
             "- 색인 작성: %s" % now_kst(),
             "- 영상 %d건 · 대본 수집 %d건" % (
                 len(videos), sum(1 for s in state.values() if s.get("status") == "ok")),
             "", "## 전 영상 목록", "",
             "| # | 제목 | 길이 | 대본 | 영상 |", "|---|---|---|---|---|"]
    concept_hits = {k: [] for k in CONCEPTS}
    for i, v in enumerate(videos, 1):
        st = state.get(v["id"], {})
        status = {"ok": "O", "no_transcript": "자막없음", "error": "오류"}.get(st.get("status"), "-")
        dur = v.get("duration")
        durs = "%d:%02d" % (dur // 60, dur % 60) if dur else "-"
        lines.append("| %d | %s | %s | %s | [%s](%s) |" % (
            i, v["title"].replace("|", "/"), durs, status, v["id"], v["url"]))
        text = v["title"].lower()
        md = st.get("md")
        if md and os.path.exists(md):
            try:
                with open(md, "r", encoding="utf-8") as f:
                    text += "\n" + f.read().lower()
            except OSError:
                pass
        for key, words in CONCEPTS.items():
            if any(w in text for w in words):
                concept_hits[key].append((v["title"], v["url"]))
    lines += ["", "## 개념 색인 (제목·대본 본문에서 검색)", ""]
    for key in CONCEPTS:
        hits = concept_hits[key]
        lines.append("### %s — %d건" % (key, len(hits)))
        for title, url in hits[:40]:
            lines.append("- %s" % title.replace("\n", " "))
        lines.append("")
    with open(INDEX, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    log("색인 저장 → %s (%d줄)" % (INDEX, len(lines)))
    return 0


def cmd_status(args):
    data = read_json(VIDEOS, {})
    state = read_json(STATE, {})
    videos = data.get("videos", [])
    ok = sum(1 for s in state.values() if s.get("status") == "ok")
    none_t = sum(1 for s in state.values() if s.get("status") == "no_transcript")
    err = sum(1 for s in state.values() if s.get("status") == "error")
    log("목록 %d건 · 대본 %d · 자막없음 %d · 오류 %d · 미수집 %d" % (
        len(videos), ok, none_t, err, max(0, len(videos) - len(state))))
    return 0


def main():
    if off_flag():
        log("YT_ICT_V1=0 → 꺼져 있음. 아무것도 하지 않습니다.")
        return 0
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    pf = sub.add_parser("fetch")
    pf.add_argument("--budget", type=float, default=40.0)
    pf.add_argument("--limit", type=int, default=0)
    pf.add_argument("--force", action="store_true")
    sub.add_parser("index")
    sub.add_parser("status")
    a = p.parse_args()
    return {"list": cmd_list, "fetch": cmd_fetch,
            "index": cmd_index, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_yt_ict_circle', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
