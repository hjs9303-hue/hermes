#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""노래 900곡 가사 밀림 한 번에 재기 (bulk).

- 노래 정보(music_metadata.json)에 있는 곡을 한 곡씩 재요.
- 자막 첫 줄과 가사 첫 줄을 비교해서 밀린 초를 재고, 노래 정보에 저장해요.
- 부하 1분 평균이 10을 넘으면 60초 쉬었다가 이어서 해요.
- 진행 상황은 /mnt/nas_10tb/music/lyrics_offset_bulk_state.json에 적어요.
- 이미 잰 곡은 건너뛰어요. (다시 켜도 이어서 해요.)
- 다 끝나면 끝났다고 적어요.
"""
# 261220-438: 도움말·오타 인자에서 일괄 측정이 돌지 않게 먼저 막는다
import sys as _sys
if _sys.argv[1:] in (["-h"], ["--help"]):
    print("사용법: lyrics_offset_bulk.py  (인자 없이 실행하면 가사 밀림 일괄 측정)")
    raise SystemExit(0)
if _sys.argv[1:]:
    print("사용법: lyrics_offset_bulk.py", file=_sys.stderr)
    raise SystemExit(2)
import json
try:
    from dynamic_load_limit import get_load_limit as _dyn_load_limit
except Exception:
    _dyn_load_limit = lambda b=15.0: b

import math
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, "/home/fred9303/.hermes/services/runtime/dashboard")
import study_audio_api as eng
import music_meta as mm

STATE_FILE = Path("/mnt/nas_10tb/music/lyrics_offset_bulk_state.json")
SLEEP_BETWEEN = 2.0
LOAD_LIMIT = _dyn_load_limit(15.0)


def now_s():
    return datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M:%S")


def load_avg():
    try:
        with open("/proc/loadavg", encoding="utf-8") as f:
            return float(f.read().split()[1])  # 261224 GATEFIX: load5
    except Exception:
        return 0.0


def save_state(st):
    # 261220-1744A: 상태 쓰기 실패를 숨기지 않는다
    try:
        st["updated_at"] = now_s()
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        tmp.replace(STATE_FILE)
        return True
    except OSError as e:
        print("상태 저장 실패: %s (%s)" % (STATE_FILE, e), file=sys.stderr)
        return False


def main():
    try:
        st = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if not isinstance(st, dict):
            st = {}
    except (OSError, ValueError):
        st = {}
    st.setdefault("started_at", now_s())
    st.setdefault("done", 0)
    st.setdefault("ok", 0)
    st.setdefault("zero", 0)
    st.setdefault("unmeasurable", 0)
    st.setdefault("failed", 0)
    st.setdefault("skipped", 0)
    # 261220-438: 상태 숫자가 글자로 깨져도 더하기에서 죽지 않게
    for _k in ("done", "ok", "zero", "unmeasurable", "failed", "skipped"):
        _v = st.get(_k)
        try:
            st[_k] = 0 if isinstance(_v, bool) else max(0, int(_v or 0))
        except (TypeError, ValueError, OverflowError):
            st[_k] = 0
    st["status"] = "running"
    st["pid"] = __import__("os").getpid()
    save_state(st)

    _bf = mm.load_backfill()
    songs = _bf.get("songs") if isinstance(_bf, dict) else []
    if not isinstance(songs, list):
        songs = []
    cands = []
    for s in songs:
        if not isinstance(s, dict):
            continue
        title = str(s.get("title") or "").strip()
        artist = str(s.get("artist") or "").strip()
        _dur_raw = s.get("duration_sec")
        try:
            _dur_f = float(_dur_raw or 0)
            dur = 0 if isinstance(_dur_raw, bool) or not math.isfinite(_dur_f) else int(_dur_f)
        except (TypeError, ValueError, OverflowError):
            dur = 0
        if title and artist and dur > 0:
            cands.append((artist, title, dur))
    st["total"] = len(cands)
    print("total=%d already_done=%d" % (len(cands), st["done"]), flush=True)
    if not cands:
        # 261220-1744A: 곡 0건을 done 성공으로 숨기지 않는다
        st["status"] = "error"
        st["error"] = "측정할 곡이 없어요"
        st["finished_at"] = now_s()
        save_state(st)
        print(st["error"], file=sys.stderr)
        return 1
    save_state(st)
    run_attempted = 0
    run_success = 0

    for artist, title, dur in cands:
        st["last"] = "%s - %s (%s초)" % (artist, title, dur)
        try:
            if mm.is_lyrics_offset_checked(artist, title, dur):
                st["skipped"] = st.get("skipped", 0) + 1
                st["done"] = st.get("done", 0) + 1
                continue
        except Exception:
            pass
        while load_avg() > LOAD_LIMIT:
            st["status"] = "waiting_load"
            save_state(st)
            time.sleep(60)
        st["status"] = "running"
        run_attempted += 1
        try:
            off, res = eng._lyr_measure_offset(artist, title, dur)
        except Exception:
            off, res = None, "no"
        try:
            if res in ("ok", "zero"):
                if mm.set_lyrics_offset(artist, title, off, dur):
                    run_success += 1
                    if res == "ok":
                        st["ok"] = st.get("ok", 0) + 1
                    else:
                        st["zero"] = st.get("zero", 0) + 1
                else:
                    st["failed"] = st.get("failed", 0) + 1
            elif res == "no":
                if mm.mark_lyrics_offset_unmeasurable(artist, title, dur):
                    run_success += 1
                    st["unmeasurable"] = st.get("unmeasurable", 0) + 1
                else:
                    st["failed"] = st.get("failed", 0) + 1
            else:
                st["failed"] = st.get("failed", 0) + 1
        except Exception:
            st["failed"] = st.get("failed", 0) + 1
        st["done"] = st.get("done", 0) + 1
        save_state(st)
        time.sleep(SLEEP_BETWEEN)

    if run_attempted and run_success == 0:
        # 261220-1744A: 이번 실행 전부 실패를 done 성공으로 숨기지 않는다
        st["status"] = "error"
        st["error"] = "이번 실행 측정 전부 실패"
        st["finished_at"] = now_s()
        save_state(st)
        print(st["error"], file=sys.stderr)
        return 1
    st["status"] = "done"
    st["finished_at"] = now_s()
    if not save_state(st):
        return 1
    print("DONE total=%d ok=%d zero=%d unmeasurable=%d failed=%d skipped=%d" % (
        st.get("total", 0), st.get("ok", 0), st.get("zero", 0),
        st.get("unmeasurable", 0), st.get("failed", 0), st.get("skipped", 0)), flush=True)
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
