#!/usr/bin/env python3
"""무토큰 oEmbed 일일 생존 체크 — 막힌 유튜브 영상을 지우지 않고 격리 목록에 적어요.

- 대상: /mnt/nas_10tb/music/music_metadata.json 의 youtube_id
- 하루 한 번, 한 번에 최대 200개씩 돌아가며 확인해요 (상태 파일에 다음 자리 기록).
- oEmbed 가 401/403/404 면 격리, 200 이면 격리에서 빼요. 네트워크 오류는 판단하지 않아요.
- 결과: dashboard/data/music_video_isolation.json (검색·공식 표시에서 제외하는 데 써요)
사용: music_oembed_check.py [--limit N] [--dry]
"""
import argparse, json, pathlib, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

META = pathlib.Path("/mnt/nas_10tb/music/music_metadata.json")
OUT = pathlib.Path.home() / ".hermes/services/runtime/dashboard/data/music_video_isolation.json"
STATE = OUT.with_name("music_oembed_state.json")


def load_json(p, default):
    # 261220-1421: 파일 없음만 기본값, 깨짐은 올려서 옛 격리목록을 덮지 않게
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def check(vid, opener=urllib.request.urlopen):
    url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(
        "https://www.youtube.com/watch?v=" + vid, safe="")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with opener(req, timeout=6) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0  # 네트워크 문제 — 격리 판단 안 함


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    # 261220-917: 한 건도 확인하지 않고 성공으로 끝나는 한도값 차단
    if a.limit < 1:
        ap.error("--limit는 1 이상이어야 합니다")
    # 261220-md1343: 메타 없음·깨짐을 '대상 없음' 성공으로 읽지 않는다
    try:
        meta = json.loads(META.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"oembed: 메타를 읽지 못했어요: {META} ({str(e)[:120]})", file=sys.stderr)
        return 1
    songs = meta.get("songs") if isinstance(meta, dict) else None
    if not isinstance(songs, list):
        print(f"oembed: 메타 형식이 이상해요: {META}", file=sys.stderr)
        return 1
    ids = []
    seen = set()
    for s in songs:
        if not isinstance(s, dict):
            continue  # 261219-MOE1: 깨진 한 건 때문에 전체 격리 체크가 죽지 않게
        raw_v = s.get("youtube_id")
        v = raw_v.strip() if isinstance(raw_v, str) else ""  # 261220-176: 숫자 영상번호는 확인 대상 아님
        if v and v not in seen:
            seen.add(v); ids.append(v)
    if not ids:
        # 261220-MD1855E: 곡은 있는데 영상번호가 전부 비면 메타 깨짐이라 성공이 아니다
        if songs:
            print(f"oembed: 곡 {len(songs)}개인데 확인할 영상번호가 없어요", file=sys.stderr)
            return 1
        print("oembed: 대상 없음"); return 0
    try:
        state = load_json(STATE, {})
        out_data = load_json(OUT, {})
    except Exception as e:
        print(f"oembed: 격리·상태 파일을 읽지 못해 덮지 않았어요: ({str(e)[:120]})", file=sys.stderr)
        return 1
    if not isinstance(state, dict) or not isinstance(out_data, dict):
        print("oembed: 격리·상태 파일 모양이 이상해 덮지 않았어요", file=sys.stderr)
        return 1
    # 261220-1807F: bool·소수 자리는 자리로 읽지 않는다
    raw_next = state.get("next") if isinstance(state, dict) else None
    start = raw_next % len(ids) if isinstance(raw_next, int) and not isinstance(raw_next, bool) else 0
    batch = [ids[(start + i) % len(ids)] for i in range(min(a.limit, len(ids)))]
    if not batch:
        print("oembed: 확인할 영상이 없어요", file=sys.stderr); return 1
    iso_list = out_data.get("isolated", [])
    if not isinstance(iso_list, list):
        print("oembed: 격리 목록 모양이 이상해 덮지 않았어요", file=sys.stderr)
        return 1
    iso = {r["video_id"].strip(): r for r in iso_list
           if isinstance(r, dict) and isinstance(r.get("video_id"), str) and r["video_id"].strip()}
    now = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST")
    alive = blocked = unknown = 0
    first_unknown = None
    for i, vid in enumerate(batch):
        code = check(vid)
        if code == 200:
            alive += 1; iso.pop(vid, None)
        elif code in (401, 403, 404):
            blocked += 1
            iso[vid] = {"video_id": vid, "status": code, "checked_at": now, "reason": "oembed_blocked"}
        else:
            unknown += 1
            if first_unknown is None:
                first_unknown = i  # 261220-1807F: 판단불가는 건너뛰지 않고 다음에 다시 본다
        time.sleep(0.05)
    print(f"oembed: 확인 {len(batch)} 살아있음 {alive} 막힘 {blocked} 판단불가 {unknown} 격리합계 {len(iso)}")
    # 261220-md1343: 전부 판단불가면 성공이 아니고, 상태 자리를 넘겨 묶음을 건너뛰지 않는다
    if unknown == len(batch):
        print("oembed: 전부 판단불가라 다음에 같은 묶음을 다시 확인해요", file=sys.stderr)
        return 1
    if not a.dry:
        try:
            OUT.parent.mkdir(parents=True, exist_ok=True)
            tmp = OUT.with_suffix(".tmp")
            tmp.write_text(json.dumps({"updated_at": now, "isolated": sorted(iso.values(), key=lambda r: r["video_id"])},
                                      ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            tmp.replace(OUT)
            # 261220-1807F: 판단불가가 있으면 그 자리부터 다시 확인, 상태도 원자 쓰기
            advance = first_unknown if first_unknown is not None else len(batch)
            stmp = STATE.with_suffix(".tmp")
            stmp.write_text(json.dumps({"next": (start + advance) % len(ids), "checked_at": now,
                                        "total": len(ids)}, ensure_ascii=False), encoding="utf-8")
            stmp.replace(STATE)
        except OSError as e:
            # 261220-400: 저장 실패는 traceback 대신 또렷한 실패로 알린다
            print(f"oembed: 결과 저장 실패: {OUT} ({e})", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
