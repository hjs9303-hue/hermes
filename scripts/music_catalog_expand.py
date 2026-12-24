#!/usr/bin/env python3
"""유튜브 전체 규모 확장 수집기 (261219-YTALL).
차트·인기 가수부터 공식 뮤직비디오·공식 무대만 선별해 stage_videos/music_videos에 합친다.
새 타이머 없이 매일 차트 수집(music_chart_daily_sync)에서 호출된다. 회전 커서로 매일 다음 가수 묶음을 넓힌다.
"""
import json, os, re, shutil, subprocess, sys, time
from datetime import datetime
from zoneinfo import ZoneInfo

DATA = os.path.expanduser("~/.hermes/services/runtime/dashboard/data")
YTDLP = os.path.expanduser("~/.hermes/hermes-agent/.venv/bin/yt-dlp")
# 261224-DOCKER-BRIDGE: bgutil-provider(도커 :4416) POT 제공자 직결
BGUTIL_EXTRACTOR = "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416"
STATE = os.path.join(DATA, "music_catalog_expand_state.json")

BROADCAST = ["Mnet TV","M2","Mnet K-POP","KBS Kpop","KBS WORLD TV","SBSKPOP X INKIGAYO",
 "SBSKPOP ZOOM","MBCkpop","MBC WORLD","딩고 뮤직 / dingo music","1theK (원더케이)",
 "1theK Originals","1theK Originals - 원더케이 오리지널","STONE MUSIC","SBS Radio 에라오",
 "Beginagain 비긴어게인","JTBC Music","MBC MUSIC","KBS Kpop2"]
BAD_TITLE = re.compile(r"직캠|fancam|fan cam|가사|lyrics|1시간|반복|loop|audio only|official audio|"
  r"커버|cover|리액션|reaction|노래방|karaoke|inst\.|MR제거|MR 제거|shorts|#shorts", re.I)

def load(name, default):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f: return json.load(f)
    except Exception: return default

def save_atomic(name, obj):
    os.makedirs(DATA, exist_ok=True)
    path = os.path.join(DATA, name)
    if os.path.exists(path):
        shutil.copy2(path, path + ".bak_ytall_" + datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d_%H%M%S"))
    tmp = path + ".tmp_ytall"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)

def norm(s):
    # 261220-208: 숫자 등 깨진 모양은 빈 값으로
    return re.sub(r"[^0-9a-z가-힣]", "", s.lower()) if isinstance(s, str) else ""

def _as_dict(v): return v if isinstance(v, dict) else {}

def _as_list(v): return v if isinstance(v, list) else []

def seed_artists():
    """오늘 차트 가수 → 내 가수 → 별칭 사전 순으로, 자료가 적은 가수부터."""
    day = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d")
    seeds, seen = [], set()
    for pat in [f"music_chart_{day}.json", f"music_chart_bugs_{day}.json", f"music_chart_billboard_{day}.json"]:
        d = _as_dict(load(pat, {}))
        for i in _as_list(d.get("items")):
            if not isinstance(i, dict): continue
            a = i.get("artist").strip() if isinstance(i.get("artist"), str) else ""
            if a and norm(a) not in seen: seen.add(norm(a)); seeds.append(a)
    for a in _as_list(_as_dict(load("my_artists.json", {})).get("artists")):
        if isinstance(a, str) and a and norm(a) not in seen: seen.add(norm(a)); seeds.append(a)
    for a in _as_dict(_as_dict(load("music_artist_aliases.json", {})).get("artists")):
        if norm(a) not in seen: seen.add(norm(a)); seeds.append(a)
    return seeds

def search(query, n=15):
    try:
        r = subprocess.run([YTDLP, "--flat-playlist", "--dump-json", "--no-warnings",
                            "--extractor-args", BGUTIL_EXTRACTOR,
                            f"ytsearch{n}:{query}"], capture_output=True, text=True, timeout=90)
        if r.returncode != 0:
            # 261220-1744C: 검색 실패와 정상 빈결과를 가른다
            return None
        out = []
        for line in r.stdout.splitlines():
            try: out.append(json.loads(line))
            except Exception: pass
        return out
    except Exception:
        return None

def is_official(channel, artist, aliases, meta_channels):
    if not isinstance(channel, str) or not channel: return False
    if channel in BROADCAST or channel in (meta_channels or set()): return True
    c = norm(channel)
    names = [artist] + [a for a in aliases if isinstance(a, str)] if isinstance(aliases, (list, tuple)) else [artist]
    return any(norm(x) and (norm(x) in c or c in norm(x)) for x in names)

def run(batch=12):
    if isinstance(batch, bool) or not isinstance(batch, int) or batch < 1:
        print(USAGE, file=sys.stderr)
        return 2
    stage = _as_dict(load("stage_videos.json", {"videos": []}))
    mv = _as_dict(load("music_videos.json", {"videos": []}))
    for _d in (stage, mv):
        _d["videos"] = [v for v in _as_list(_d.get("videos")) if isinstance(v, dict)]
    meta = _as_dict(load("music_meta.json", {}))
    meta_channels = {c for c in _as_dict(meta.get("channels")) if isinstance(c, str)} | {c for c in _as_list(meta.get("official_channels")) if isinstance(c, str)}
    alias_map = _as_dict(_as_dict(load("music_artist_aliases.json", {})).get("artists"))
    state = _as_dict(load("music_catalog_expand_state.json", {"cursor": 0, "runs": []}))
    have = {v.get("video_id") for v in stage["videos"]} | {v.get("video_id") for v in mv["videos"]}
    counts = {}
    for v in stage["videos"] + mv["videos"]:
        counts[norm(v.get("artist"))] = counts.get(norm(v.get("artist")), 0) + 1
    before = {"stage": len(stage["videos"]), "mv": len(mv["videos"]),
              "artists": len({norm(v.get('artist')) for v in stage['videos'] + mv['videos'] if v.get('artist')})}
    seeds = seed_artists()
    if not seeds:
        # 261220-1744C: 씨앗 0명을 성공으로 숨기지 않고 커서도 안 움직인다
        print("catalog_expand: 씨앗 가수가 없어요", file=sys.stderr)
        return 1
    # 자료 적은 가수 우선, 커서로 회전
    seeds.sort(key=lambda a: counts.get(norm(a), 0))
    _cur = state.get("cursor", 0)
    start = (_cur if isinstance(_cur, int) and not isinstance(_cur, bool) and _cur >= 0 else 0) % max(len(seeds), 1)
    picked = [seeds[(start + i) % len(seeds)] for i in range(min(batch, len(seeds)))] if seeds else []
    added_stage = added_mv = 0; per = {}
    search_calls = search_failed = 0
    for artist in picked:
        info = _as_dict(alias_map.get(artist, {}))
        aliases = [info.get("official", "")] + _as_list(info.get("aliases"))
        queries = [(f"{artist} official MV", "mv"), (f"{artist} 무대 방송", "stage")]
        for q, kind in queries:
            search_calls += 1
            _entries = search(q)
            if _entries is None:
                search_failed += 1
                continue
            for e in _entries:
                if not isinstance(e, dict): continue
                vid = e.get("id"); title = e.get("title") if isinstance(e.get("title"), str) else ""
                channel = e.get("channel") if isinstance(e.get("channel"), str) else (e.get("uploader") if isinstance(e.get("uploader"), str) else "")
                if not vid or vid in have or BAD_TITLE.search(title): continue
                if not is_official(channel, artist, aliases, meta_channels): continue
                if norm(artist) not in norm(title) and not any(norm(a) in norm(title) for a in aliases if a):
                    if channel not in BROADCAST: continue
                item = {"title": title, "raw_title": title, "artist": artist, "channel": channel,
                        "video_id": vid, "thumb": f"https://i.ytimg.com/vi/{vid}/hq720.jpg",
                        "views": e.get("view_count") or 0, "duration": e.get("duration") or 0,
                        "official": True, "official_score": 80 if kind == "mv" else 60,
                        "video_type": "공식 뮤직비디오" if kind == "mv" else "방송 공연",
                        "program_tags": [], "tags": ["공식 뮤직비디오" if kind == "mv" else "방송 공연", artist],
                        "agency_tags": [info["agency"]] if info.get("agency") else [],
                        "artist_tags": [artist], "trust_score": 85, "quality_pass": True,
                        "kind": kind, "song": title, "source": "ytall_expand"}
                if kind == "mv": mv["videos"].append(item); added_mv += 1
                else: stage["videos"].append(item); added_stage += 1
                have.add(vid); per[artist] = per.get(artist, 0) + 1
    if search_calls and search_failed == search_calls:
        # 261220-1744C: 검색 전부 실패면 커서를 전진시키지 않는다
        print("catalog_expand: 검색 전부 실패", file=sys.stderr)
        return 1
    now = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    for d in (stage, mv):
        d["count"] = len(d["videos"]); d["updated"] = now
    try:
        if added_stage: save_atomic("stage_videos.json", stage)
        if added_mv: save_atomic("music_videos.json", mv)
    except OSError as e:
        # 261220-406: 저장 실패는 traceback 대신 또렷한 실패로 알린다
        print(f"catalog_expand: 결과 저장 실패: {DATA} ({e})", file=sys.stderr)
        return 1
    after = {"stage": len(stage["videos"]), "mv": len(mv["videos"]),
             "artists": len({norm(v.get('artist')) for v in stage['videos'] + mv['videos'] if v.get('artist')})}
    state["cursor"] = start + len(picked)
    if not isinstance(state.get("runs"), list): state["runs"] = []
    state["runs"].append({"at": now, "picked": picked, "added_stage": added_stage,
                                        "added_mv": added_mv, "before": before, "after": after})
    state["runs"] = state["runs"][-30:]
    try:
        save_atomic("music_catalog_expand_state.json", state)
    except OSError as e:
        print(f"catalog_expand: 상태 저장 실패: {DATA} ({e})", file=sys.stderr)
        return 1
    print(json.dumps({"before": before, "after": after, "added_stage": added_stage,
                      "added_mv": added_mv, "per_artist": per, "picked": picked}, ensure_ascii=False))
    return 0

USAGE = "사용법: music_catalog_expand.py [가수 수]  (인자 없음: 12)"

if __name__ == "__main__":
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE); raise SystemExit(0)
    try:
        n = int(args[0]) if len(args) == 1 else 12
        if len(args) > 1 or n < 1:
            raise ValueError
    except ValueError:
        print(USAGE, file=sys.stderr); raise SystemExit(2)
    rc = run(n)
    try:
        import music_smtm_old_collect
        music_smtm_old_collect.run()
    except Exception as e:
        print("smtm_old_collect skip", e)
    raise SystemExit(rc)

