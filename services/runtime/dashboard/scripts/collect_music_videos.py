#!/usr/bin/env python3
"""유명한 가수 공식 뮤직비디오 자료 수집기.

가수마다 "<공식 이름> official MV"로 ytsearch20 검색해서
공식 뮤직비디오이고 공식 점수 70점 이상인 것만 골라
data/music_videos.json 에 저장한다. 다시 돌리면 자료가 새로 만들어진다.

실행: python3 scripts/collect_music_videos.py
"""
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

DASH = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DASH))
import music_meta  # noqa: E402

# study_audio/youtube.py 의 _yt_base() 와 같은 실행 조건을 쓴다.
YTDLP = "/home/fred9303/.hermes/hermes-agent/.venv/bin/yt-dlp"
NODE = "/home/fred9303/.local/bin/node"


def yt_base():
    args = ["--no-warnings", "--no-playlist"]
    if Path(NODE).exists():
        args += ["--js-runtimes", "node:%s" % NODE]
    args += ["--extractor-args", "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416"]
    return args


# (보여줄 이름, 검색에 쓸 공식 이름) — 한국 가수는 이름 연결 목록의 공식 이름을 쓴다.
ARTISTS = [
    ("방탄소년단", "BTS"), ("블랙핑크", "BLACKPINK"), ("아이유", "IU"),
    ("뉴진스", "NewJeans"), ("아이브", "IVE"), ("에스파", "aespa"),
    ("르세라핌", "LE SSERAFIM"), ("트와이스", "TWICE"), ("세븐틴", "SEVENTEEN"),
    ("스트레이키즈", "Stray Kids"), ("엔하이픈", "ENHYPEN"), ("엑소", "EXO"),
    ("레드벨벳", "Red Velvet"), ("마마무", "MAMAMOO"), ("싸이", "PSY"),
    ("태연", "TAEYEON"), ("빅뱅", "BIGBANG"), ("샤이니", "SHINee"),
    ("소녀시대", "Girls' Generation"), ("데이식스", "DAY6"), ("악뮤", "AKMU"),
    ("로제", "ROSÉ"), ("정국", "Jung Kook"), ("지민", "Jimin"),
    ("Taylor Swift", "Taylor Swift"), ("Ariana Grande", "Ariana Grande"),
    ("Ed Sheeran", "Ed Sheeran"), ("Billie Eilish", "Billie Eilish"),
    ("Dua Lipa", "Dua Lipa"), ("Bruno Mars", "Bruno Mars"),
    ("Justin Bieber", "Justin Bieber"), ("Adele", "Adele"),
    ("Coldplay", "Coldplay"), ("Maroon 5", "Maroon 5"),
    ("Imagine Dragons", "Imagine Dragons"), ("Lady Gaga", "Lady Gaga"),
    ("Beyoncé", "Beyoncé"), ("Rihanna", "Rihanna"),
    ("Eminem", "Eminem"), ("Shakira", "Shakira"),
]

EXCLUDE = re.compile(
    r"게임|\bgame\b|티저|teaser|비하인드|behind|연습|practice|안무|choreography|"
    r"커버|\bcover\b|리액션|reaction|가사|lyric|모음|playlist|메들리|medley|"
    r"직캠|fancam|페이스캠|facecam|리믹스 모음|1시간|1\s*hour|loop|"
    r"making|메이킹|interview|인터뷰|trailer|예고|shorts|#shorts",
    re.I,
)

MAX_PER_ARTIST = 6
FIRST_PASS_PER_ARTIST = 4
TARGET_TOTAL = 155


def alias_variants(display, official):
    names = {display, official}
    try:
        table = json.loads((DASH / "data" / "music_artist_aliases.json").read_text(encoding="utf-8")).get("artists") or {}
        info = table.get(display) or {}
        if info.get("official"):
            names.add(info["official"])
        for a in info.get("aliases") or []:
            names.add(a)
    except (OSError, ValueError):
        pass
    return sorted((n for n in names if n), key=len, reverse=True)


def strip_leading_artist(title, variants):
    """clean_title 뒤에도 앞에 남은 가수 이름을 한 번 더 뗀다."""
    out = title.strip()
    for name in variants:
        pat = re.compile(
            r"^" + re.escape(name) + r"(?:\s*\([^)]*\))?\s*(?:[-–—:|·_]\s*)?",
            re.I,
        )
        new = pat.sub("", out, count=1).strip(" -–—|·,")
        if new and new != out:
            out = new
            break
    # "BTS (방탄소년단) - 제목"처럼 괄호 이름이 앞에 남은 경우
    m = re.match(r"^\([^)]*\)\s*(?:[-–—:|·]\s*)?", out)
    if m:
        rest = out[m.end():].strip(" -–—|·,")
        if len(rest) >= 2:
            out = rest
    return out if len(out) >= 2 else title


def search_artist(display, official):
    q = "%s official MV" % official
    cmd = [YTDLP] + yt_base() + ["--flat-playlist", "--dump-single-json", "ytsearch20:%s" % q]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    data = json.loads(out.stdout or "{}")
    entries = [e for e in (data.get("entries") or []) if e and e.get("id")]
    if not entries:
        raise RuntimeError("no entries rc=%s err=%s" % (out.returncode, (out.stderr or "")[-160:]))
    variants = alias_variants(display, official)
    kept = []
    for e in entries:
        raw = (e.get("title") or "").strip()
        channel = (e.get("channel") or e.get("uploader") or "").strip()
        # 검색 결과 채널 이름 뒤에 함께한 채널이 붙어 오는 경우("STARSHIP and IVE",
        # "HYBE LABELS and 2 more") 실제 주인 채널인 앞부분만 쓴다.
        if " and " in channel:
            channel = channel.split(" and ")[0].strip()
        dur = int(e.get("duration") or 0)
        if e.get("live_status") in ("is_live", "is_upcoming"):
            continue
        if not (60 <= dur <= 600):
            continue
        if EXCLUDE.search(raw):
            continue
        thumbs = e.get("thumbnails") or []
        thumb = ""
        if thumbs:
            thumb = thumbs[len(thumbs) // 2].get("url") or thumbs[-1].get("url") or ""
        if not thumb:
            thumb = e.get("thumbnail") or ""
        vt = music_meta.video_type(raw, channel, artist=display)
        if vt != "공식 뮤직비디오":
            continue
        score = music_meta.score_official(raw, channel, artist=display, thumbnail=thumb)[0]
        if score < 70:
            continue
        title = strip_leading_artist(music_meta.clean_title(raw, channel), variants)
        meta = music_meta.normalize(str(e.get("id")), raw, channel,
                                    thumbnail=thumb, artist=display)
        # 품질 관문: 공식 점수 70점 이상이어도 신뢰도가 낮으면 올리지 않는다.
        if not meta.get("quality_pass"):
            continue
        kept.append({
            "title": title,
            "raw_title": raw,
            "artist": display,
            "channel": channel,
            "video_id": str(e.get("id")),
            "thumb": thumb,
            "views": int(e.get("view_count") or 0),
            "duration": dur,
            "official": True,
            "official_score": int(score),
            "video_type": "공식 뮤직비디오",
            "program_tags": meta.get("program_tags") or [],
            "agency_tags": meta.get("agency_tags") or [],
            "artist_tags": meta.get("artist_tags") or [],
            "trust_score": meta.get("trust_score") or 0,
            "quality_pass": True,
            "tags": meta.get("tags") or ["공식 뮤직비디오"],
        })
        if len(kept) >= MAX_PER_ARTIST:
            break
    return kept


def main():
    per_artist = {}
    failed = []
    for i, (display, official) in enumerate(ARTISTS):
        if i:
            time.sleep(2)
        try:
            kept = search_artist(display, official)
            per_artist[display] = kept
            print("%s: %d건" % (display, len(kept)), flush=True)
        except Exception as exc:  # noqa: BLE001
            failed.append((display, official))
            per_artist[display] = []
            print("%s: 실패 %s" % (display, str(exc)[:160]), flush=True)
    for display, official in failed:
        time.sleep(2)
        try:
            kept = search_artist(display, official)
            per_artist[display] = kept
            print("%s: 다시 시도 %d건" % (display, len(kept)), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("%s: 다시 시도도 실패 %s" % (display, str(exc)[:160]), flush=True)

    # 가수마다 먼저 4건씩 담고, 목표에 모자라면 5·6번째를 번갈아 채운다.
    seen = set()
    chosen = {name: [] for name, _ in ARTISTS}

    def take(name, limit):
        for v in per_artist.get(name) or []:
            if len(chosen[name]) >= limit:
                break
            if v["video_id"] in seen:
                continue
            seen.add(v["video_id"])
            chosen[name].append(v)

    for name, _ in ARTISTS:
        take(name, FIRST_PASS_PER_ARTIST)
    total = sum(len(v) for v in chosen.values())
    round_no = FIRST_PASS_PER_ARTIST + 1
    while total < TARGET_TOTAL and round_no <= MAX_PER_ARTIST:
        for name, _ in ARTISTS:
            if total >= TARGET_TOTAL:
                break
            before = len(chosen[name])
            take(name, round_no)
            total += len(chosen[name]) - before
        round_no += 1

    # 화면에서 다양하게 보이도록 가수별로 번갈아 섞는다.
    videos = []
    for idx in range(MAX_PER_ARTIST):
        for name, _ in ARTISTS:
            if idx < len(chosen[name]):
                videos.append(chosen[name][idx])

    now = datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds")
    payload = {"updated": now, "count": len(videos), "videos": videos}
    out_path = DASH / "data" / "music_videos.json"
    tmp = out_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(out_path)

    scores = [v["official_score"] for v in videos]
    summary = {
        "artists": len(ARTISTS),
        "artists_with_videos": sum(1 for v in chosen.values() if v),
        "count": len(videos),
        "per_artist": {name: len(chosen[name]) for name, _ in ARTISTS},
        "score_min": min(scores) if scores else 0,
        "score_max": max(scores) if scores else 0,
        "with_views": sum(1 for v in videos if v["views"] > 0),
        "failed": [name for name, _ in failed],
        "examples": [{"raw_title": v["raw_title"], "title": v["title"], "artist": v["artist"]}
                     for v in videos[:3]],
        "updated": now,
    }
    print("SUMMARY " + json.dumps(summary, ensure_ascii=False), flush=True)
    return 0 if len(videos) > 100 else 2


if __name__ == "__main__":
    raise SystemExit(main())
