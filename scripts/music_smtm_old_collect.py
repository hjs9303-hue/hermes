#!/usr/bin/env python3
"""쇼미더머니 옛 시즌(1~8) 엠넷 공식 무대 수집 (261219-SMTMOLD).
새 타이머 없이 기존 수집(music_catalog_expand)에서 호출된다.
엠넷 공식 채널(Mnet TV, Mnet K-POP, M2)만, 개인 재업로드·음원 위장 제외.
"""
import json, math, os, re, shutil, subprocess, sys
from datetime import datetime
from zoneinfo import ZoneInfo

DATA = os.path.expanduser("~/.hermes/services/runtime/dashboard/data")
YTDLP = os.path.expanduser("~/.hermes/hermes-agent/.venv/bin/yt-dlp")
# 261224-DOCKER-BRIDGE: bgutil-provider(도커 :4416) POT 제공자 직결
BGUTIL_EXTRACTOR = "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416"
ALLOWED = {"Mnet TV", "Mnet K-POP", "M2"}
BAD = re.compile(r"예고|티저|teaser|하이라이트|highlight|몰아보기|모아보기|인터뷰|비하인드|메이킹|리액션|reaction|직캠|fancam|가사|lyrics|audio only|official audio|뮤직비디오|official mv|음원 공개|스포일러|shorts|#shorts|1시간|선공개|첫만남|피처링군단|binge|focus|모음|미공개|탈락자|심사|평가전|예선|오디션|지원자", re.I)
STAGE_HINT = re.compile(r"무대|공연|본선|세미|파이널|final|결승|미션|배틀|싸이퍼|cypher|디스|풀버전|full ver|♬|@|ep\.?\s*\d+|\d+회", re.I)

def _s(v): return v if isinstance(v, str) else ""

def season_of(title):
    # 261220-224: 숫자 등 깨진 제목은 빈 값으로
    t = _s(title)
    m = re.search(r"show me the money\s*777|쇼미더머니\s*777|SMTM\s*777", t, re.I)
    if m: return 7
    m = re.search(r"(?:show me the money|쇼미더머니|SMTM|쇼미)\s*(\d{1,2})\b", t, re.I)
    if m:
        n = int(m.group(1))
        return n if 1 <= n <= 12 else None
    m = re.search(r"(?:쇼미더머니\s*)?시즌\s*(\d)", t)
    if m: return int(m.group(1))
    if re.search(r"@\s*Show Me the Money\s*$", t.strip(), re.I): return 1
    return None

def episode_of(title):
    title = _s(title)
    m = re.search(r"\[(\d{1,2})회", title) or re.search(r"EP\.?\s*(\d{1,2})\b", title, re.I) \
        or re.search(r"Ep\.(\d{1,2})", title) or re.search(r"(\d{1,2})회", title)
    return int(m.group(1)) if m else None

def clean_title(title):
    t = re.sub(r"\[(ENG sub|ENG|단독|풀버전|선공개)[^\]]*\]", "", _s(title), flags=re.I)
    t = re.sub(r"^(show me the money\s*\d+|쇼미더머니\s*\d*|SMTM\s*\d+)\s*", "", t, flags=re.I)
    t = re.sub(r"\[\d+회[^\]]*\]", "", t)
    t = re.sub(r"\s*\d{6}\s*EP\.?\d+.*$", "", t, flags=re.I)
    t = re.sub(r"\s*EP\.?\d+\s*$", "", t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip(" -|")

def parse_artist_song(title):
    t = clean_title(title)
    # ♬ 곡 - 가수
    m = re.search(r"♬\s*(.+?)\s*-\s*(.+)$", t)
    if m: return m.group(2).strip(), m.group(1).strip()
    # 가수 - 곡 @ ...
    core = re.split(r"\s*@\s*", t)[0].strip()
    m = re.match(r"^(.+?)\s+-\s+(.+)$", core)
    if m and len(m.group(1)) <= 40:
        return m.group(1).strip(), m.group(2).strip()
    # 곡 (TEAM ...) - 가수들
    m = re.match(r"^(.+?)\s*\(TEAM[^)]*\)\s*-\s*(.+)$", core, re.I)
    if m: return m.group(2).strip(), m.group(1).strip()
    # TEAM ... @ 공연
    if core.upper().startswith("TEAM"):
        return core, core
    return "", core

def search(query, n=40):
    try:
        r = subprocess.run([YTDLP, "--flat-playlist", "--dump-json", "--no-warnings",
                            "--extractor-args", BGUTIL_EXTRACTOR,
                            f"ytsearch{n}:{query}"], capture_output=True, text=True, timeout=55)
        # 261220-1751A: 검색 실패와 빈 결과를 가른다 (실패=None)
        if r.returncode != 0:
            return None
        out = []
        for line in r.stdout.splitlines():
            try: out.append(json.loads(line))
            except Exception: pass
        return out
    except Exception:
        return None

QUERIES = {
    1: ["쇼미더머니1 무대 Mnet", "Show Me The Money 1 Mnet stage", "쇼미더머니 시즌1 공연 엠넷", "@Show Me the Money Mnet K-POP 로꼬", "버벌진트 Storm 쇼미더머니시즌1", "MC스나이퍼 Show Me the Money Mnet"],
    2: ["쇼미더머니2 무대 Mnet", "Show Me The Money 2 Mnet", "쇼미더머니2 본선 엠넷"],
    3: ["쇼미더머니3 무대 Mnet", "Show Me The Money 3 Mnet Ep", "쇼미더머니3 세미파이널"],
    4: ["쇼미더머니4 무대 Mnet", "Show Me The Money 4 Mnet", "쇼미더머니4 본선 공연"],
    5: ["쇼미더머니5 무대 Mnet", "Show Me The Money 5 Mnet", "쇼미더머니5 음원미션"],
    6: ["쇼미더머니6 무대 Mnet", "show me the money6 단독 공연", "쇼미더머니6 세미파이널 파이널", "쇼미더머니6 음원미션 1차 공연"],
    7: ["Show Me The Money777 무대 Mnet", "쇼미더머니777 본선", "쇼미더머니7 세미파이널"],
    8: ["Show Me The Money8 무대 Mnet", "쇼미더머니8 본선 공연", "쇼미더머니8 음원 배틀"],
}

def run():
    path = os.path.join(DATA, "stage_videos.json")
    with open(path, encoding="utf-8") as f: stage = json.load(f)
    # 261220-1751A: 깨진 모양을 빈 목록으로 덮지 않는다
    if not isinstance(stage, dict) or not isinstance(stage.get("videos"), list):
        raise ValueError("stage_videos.json 모양이 깨졌어요 (기존 파일 유지)")
    videos = stage["videos"]
    have = {v.get("video_id") for v in videos if isinstance(v, dict)}
    def counts():
        c = {}
        for v in videos:
            if not isinstance(v, dict): continue
            tags = v.get("program_tags") if isinstance(v.get("program_tags"), list) else []
            if "쇼미더머니" in tags and v.get("channel") in ALLOWED:
                c[v.get("season", "?")] = c.get(v.get("season", "?"), 0) + 1
        return c
    before = counts()
    added = {}
    enriched = 0
    # 기존 엠넷 옛시즌 항목에 화수·가수·곡 보강
    for v in videos:
        if not isinstance(v, dict): continue
        tags = v.get("program_tags") if isinstance(v.get("program_tags"), list) else []
        if "쇼미더머니" not in tags or v.get("channel") not in ALLOWED:
            continue
        raw = _s(v.get("raw_title")) or _s(v.get("title"))
        ep = episode_of(raw)
        if ep and not v.get("episode"):
            v["episode"] = ep; enriched += 1
        artist, song = parse_artist_song(raw)
        if artist and (not v.get("artist") or v.get("artist") in ALLOWED):
            v["artist"] = artist; enriched += 1
        if song and not v.get("song"):
            v["song"] = song
    searches = failures = 0
    for season, queries in QUERIES.items():
        for q in queries:
            searches += 1
            found = search(q)
            if found is None:
                failures += 1
                continue
            for e in found:
                if not isinstance(e, dict): continue
                vid = e.get("id"); title = _s(e.get("title"))
                channel = _s(e.get("channel")) or _s(e.get("uploader"))
                if not vid or vid in have or channel not in ALLOWED: continue
                if season_of(title) != season: continue
                if BAD.search(title) or not STAGE_HINT.search(title): continue
                _dur_raw = e.get("duration")
                try: dur = float(_dur_raw or 0)
                except (TypeError, ValueError, OverflowError): dur = 0
                # 261220-1751A: NaN/inf/bool 길이는 자료에 쓰지 않는다
                if isinstance(_dur_raw, bool) or not math.isfinite(dur): continue
                if dur and (dur < 60 or dur > 900): continue
                artist, song = parse_artist_song(title)
                ep = episode_of(title)
                item = {"title": clean_title(title), "raw_title": title,
                        "artist": artist or channel, "channel": channel, "video_id": vid,
                        "thumb": f"https://i.ytimg.com/vi/{vid}/hq720.jpg",
                        "views": e.get("view_count") or 0, "duration": dur,
                        "official": True, "official_score": 70, "video_type": "방송 공연",
                        "program_tags": ["쇼미더머니"],
                        "tags": ["방송 공연", "쇼미더머니", f"시즌 {season}"],
                        "agency_tags": [], "artist_tags": [artist] if artist else [],
                        "trust_score": 80, "quality_pass": True, "kind": "smtm",
                        "season": f"시즌 {season}", "song": song,
                        "source": "smtm_old_collect"}
                if ep: item["episode"] = ep
                videos.append(item); have.add(vid)
                added[season] = added.get(season, 0) + 1
    # 261220-1751A: 검색이 전부 실패하면 쓰지 않고 또렷이 실패한다
    if searches and failures == searches:
        raise RuntimeError("쇼미 옛시즌 검색이 전부 실패했어요 (기존 파일 유지)")
    now = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    stage["count"] = len(videos); stage["updated"] = now
    shutil.copy2(path, path + ".bak_smtmold_" + datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d_%H%M%S"))
    tmp = path + ".tmp_smtmold"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(stage, f, ensure_ascii=False)
    os.replace(tmp, path)
    result = {"before_mnet": before, "after_mnet": counts(), "added": added,
              "added_total": sum(added.values()), "enriched": enriched, "total": len(videos)}
    print(json.dumps(result, ensure_ascii=False))
    return result

USAGE = "사용법: music_smtm_old_collect.py [--help]\n  인자 없이 실행하면 쇼미 옛시즌 무대를 수집해 stage_videos.json에 반영합니다.\n  -h/--help: 이 도움말만 보여주고 수집·쓰기 없이 끝납니다."

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE); return 0
    if args:
        print(USAGE, file=sys.stderr); return 2
    try:
        run()
    except (OSError, ValueError, RuntimeError) as e:
        print("수집 실패: %s" % e, file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
