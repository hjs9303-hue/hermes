#!/usr/bin/env python3
"""n100_diag_snapshot.py — N100 1분 건강검진표(N100_진단스냅샷.json) + 최근완료 영수증 + 오늘의 상황판.

drive_box_0token_sync.sh 안의 heredoc(2026-12-27)을 분리해 py_compile·gitleaks 검증이 가능하게 했다.
(261227-BOTTLENECK-4-FIX 슬롯2)

이 파일이 바꾼 것:
  1) in_progress — 진행중 티켓 목록(티켓 id·owner·담당자 claimed_by·stage·마감/점유시각).
     제미나이·코덱스가 지시 전에 피클과 겹치는지 1분 건강검진표만 보고 판단할 수 있다.
  2) recent_team_bus_15 — team_bus_hub.jsonl 실제 스키마(summary/topic, from·to 없음)에 맞춰 매핑.
     옛 줄의 빈 from 은 team:log(redis) → team:ask → team_notices 순서로 실제 발신자를 찾고,
     그래도 없으면 앞머리 [이름] → '(미상)' 순. msg 앞의 '--type ... --message ' 껍데기도 정리.
"""
from __future__ import annotations

import datetime
import fcntl
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.request

HOME = pathlib.Path.home()
STATE = HOME / ".hermes" / "state"
QBASE = HOME / ".hermes" / "local_queue" / "백로그_큐"
WORKER_STATUS = HOME / ".hermes" / "worker_status"
HUB_JSONL = STATE / "team_bus_hub.jsonl"
NOTICES = STATE / "team_notices.json"
OUT_JSON = STATE / "N100_진단스냅샷.json"
# 261227-TOOLS-81-100-TOP6-WIRE #95: 원본 스냅샷에서 필요한 필드만 jq 로 뽑은 슬림 사본(에이전트가 읽는 쪽)
#   롤백: JSON_SLIM_WIRE_V1=0 → 슬림 사본을 쓰지 않는다(원본 OUT_JSON 은 그대로).
OUT_SLIM = STATE / "N100_진단스냅샷_slim.json"
_SNAP_SLIM_JQ = (
    '{generated_at, queue_counts, psi_mem, in_progress_count, recent_done_5, recent_blocked_5, '
    'recent_team_bus_15: [(.recent_team_bus_15 // [])[] | {from, to, at, msg: ((.msg // "")[0:120])}], '
    'in_progress: [(.in_progress // [])[] | {id, owner, assignee, claimed_by, stage, claimed_at, priority, mtime}]}'
)
OUT_RECEIPT = STATE / "N100_최근완료_영수증.md"
OUT_BOARD = STATE / "N100_오늘의_상황판.md"
DIAG_URL = "http://127.0.0.1:8090/diag/readonly?action="
MISSING_FROM = "(미상)"

# ---------- 261227 ZERO_TOKEN_POLL_REPLACE_V1 ③: 8대 결정론 지표 (LLM 0 · stdlib) ----------
# 롤백: ZERO_TOKEN_POLL_REPLACE_V1=0 → 지표 계산·원자 쓰기 모두 건너뛴다(옛 동작 그대로).
_OPS8_LOCK = "/tmp/n100_diag_snapshot_write.lock"
_OPS8_WAIT_OLD_MIN = 120
_OPS8_DOING_OLD_MIN = 30
_OPS8_DONE_WINDOW_SEC = 86400

# ---------- 261228 EFFECT_SCORECARD_V1 ③: 하루 1장 효과 성적표(throughput_delta) ----------
# 롤백: EFFECT_SCORECARD_V1=0 → 이 섹션 계산·기록·상황판 한 줄을 모두 건너뛴다(옛 출력과 동일).
_ESC_DB = STATE / "queue.db"
_ESC_HISTORY = STATE / "before_after_history.json"
_ESC_HEALTH = STATE / "daily_3line_health.json"
_ESC_BRIEF = STATE / "drive_bundle" / "N100_DAILY_BRIEF.md"
_ESC_WINDOW = 86400


def _esc_on() -> bool:
    return os.environ.get("EFFECT_SCORECARD_V1", "1").strip().lower() not in ("0", "false", "off", "no")


# ---------- 261228 CODEX_FREE_7D_TRACK_V1 (#120): 코덱스 없이 7일 자립 합격표 ----------
# 롤백: CODEX_FREE_7D_TRACK_V1=0 → 계산·기록·상황판 한 줄을 모두 건너뛴다(옛 출력과 동일).
#   5분 크론(drive_box_0token_sync.sh)이 부르는 이 스냅샷을 타고 '오늘' 칸을 갱신해
#   state/codex_free_7d_scorecard.json 에 날짜별 1칸씩 보존한다(새 데몬·타이머 0).
#   칸 = 날짜 · 무료 완료 건수(completed_by=muse*/keyring*/hermes*) · 무료 실행 실패 건수 ·
#        실패 0건 여부 · 합격 여부(완료>=1 그리고 실패==0) · D-day(2027-01-26 Codex 만료까지).
_CF7_SCORECARD = STATE / "codex_free_7d_scorecard.json"
_CF7_RUNS = STATE / "work_core_runs"
_CF7_DONE_ROOT = QBASE / "완료"
_CF7_DEADLINE = datetime.date(2027, 1, 26)   # Codex 만료(자립 목표일)
_CF7_GOAL_DAYS = 7
_CF7_FREE_PREFIXES = ("muse", "keyring", "hermes")
_CF7_KEEP_DAYS = 60


def _cf7_on() -> bool:
    return os.environ.get("CODEX_FREE_7D_TRACK_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _ztpr_on() -> bool:
    return os.environ.get("ZERO_TOKEN_POLL_REPLACE_V1", "1").strip() != "0"


# ---------- 261228 BOSS_CARD_WIRE_V1: 퇴근길 3줄 결재 카드 (boss_card_3line.py) ----------
# 롤백: BOSS_CARD_WIRE_V1=0 → 계산·상황판 맨 위 블록·스냅샷 키·슬림 필드를 모두 건너뛴다(옛 출력과 동일).
_BOSS_CARD_SCRIPT = HOME / ".hermes" / "scripts" / "boss_card_3line.py"


def _boss_card_on() -> bool:
    return os.environ.get("BOSS_CARD_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


# ---------- 261229-P2B VALID_DONE_CANON_V1: 유효완료 4칸 정본(factory_five_lights 한 곳) ----------
# 상황판·신호등이 함께 읽는 유일한 집계 함수 = factory_five_lights.canonical_done_4buckets.
# 롤백: VALID_DONE_CANON_V1=0 → 예전 표시 그대로(3줄 카드·성적표·Day-N·별도 줄 없음).
_VDC_CACHE = {}


def _valid_done_canon(now_ts=None):
    if os.environ.get("VALID_DONE_CANON_V1", "1").strip() == "0":
        return None
    try:
        _ts = time.time() if now_ts is None else float(now_ts)
        _key = int(_ts // 60)
        if _key in _VDC_CACHE:
            return _VDC_CACHE[_key]
        _here = os.path.dirname(os.path.abspath(__file__))
        if _here not in sys.path:
            sys.path.insert(0, _here)
        import factory_five_lights as _ffl
        cb = _ffl.canonical_done_4buckets(_ts)
        if isinstance(cb, dict) and cb.get("ok"):
            _VDC_CACHE.clear()
            _VDC_CACHE[_key] = cb
            return cb
        return None
    except Exception:  # noqa: BLE001
        return None


def _vd_fix_card_line(line, total, delta):
    """3줄 카드 1줄의 '지난 하루 완료 N건'·'완료 N건 늘었어요'를 정본 숫자로 맞춘다."""
    s = re.sub(r"지난 하루 완료 \d+건", "지난 하루 완료 %d건" % total, line, count=1)
    s = re.sub(r"경고 (\d+)건", r"운영 경고 \1건", s, count=1)   # 상단=운영 경고(scorecard ops_state) 로 이름 구분
    if isinstance(delta, int):
        if delta > 0:
            s = re.sub(r"완료 \d+건 늘었어요", "완료 %d건 늘었어요" % delta, s, count=1)
        elif delta < 0:
            s = re.sub(r"완료 \d+건 늘었어요", "완료 %d건 줄었어요" % (-delta), s, count=1)
        else:
            s = re.sub(r"완료 \d+건 늘었어요", "완료 어제와 같아요", s, count=1)
    return s


def _bc3_int(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0


def build_boss_card_3line(out: dict) -> dict:
    """퇴근길 3줄 결재 카드(boss_card_3line.py 재사용) — 새 build_card API 우선, 옛 build_boss_card 호환."""
    if not _boss_card_on():
        return {}
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("boss_card_3line", str(_BOSS_CARD_SCRIPT))
        if spec is None or spec.loader is None:
            return {"ok": False, "error": "boss_card_script_missing", "lines": [], "text": ""}
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if hasattr(mod, "build_card") and hasattr(mod, "default_paths"):
            # 11:30 갱신본: state/를 읽기 전용 직접 스캔하는 build_card(state_dir, queue_root)
            if hasattr(mod, "flag_enabled") and not mod.flag_enabled():
                return {"ok": False, "error": "flag_off_rollback", "lines": [], "text": ""}
            state_dir, queue_root = mod.default_paths()
            res = mod.build_card(state_dir, queue_root, enabled=True)
        elif hasattr(mod, "build_boss_card"):
            # 초기 설치본 호환: scorecard·queue_stats dict를 받는 build_boss_card
            c7 = out.get("codex_free_7d") if isinstance(out.get("codex_free_7d"), dict) else {}
            day = c7.get("day") if isinstance(c7.get("day"), dict) else {}
            td = out.get("throughput_delta") if isinstance(out.get("throughput_delta"), dict) else {}
            scorecard = {
                "free_done_today": _bc3_int(day.get("free_done")),
                "fail_today": _bc3_int(day.get("free_fail")),
                "streak_days": _bc3_int(c7.get("streak_days")),
                "done_24h": _bc3_int(td.get("done_24h")),
            }
            qr = out.get("queue_counts") if isinstance(out.get("queue_counts"), dict) else {}
            qdata = qr.get("data") if isinstance(qr.get("data"), dict) else {}
            res = mod.build_boss_card(scorecard, {"data": qdata})
        else:
            return {"ok": False, "error": "boss_card_api_missing", "lines": [], "text": ""}
        if isinstance(res, dict) and res.get("ok") and isinstance(res.get("lines"), list) and len(res["lines"]) == 3:
            return {
                "ok": True,
                "version": res.get("version", "1.0.0"),
                "lines": res["lines"],
                "text": res.get("text", "\n".join(res["lines"])),
                "generated_at": out.get("generated_at"),
            }
        reason = res.get("reason") if isinstance(res, dict) else None
        return {"ok": False, "error": reason or "boss_card_failed", "lines": [], "text": ""}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:120], "lines": [], "text": ""}


# ---------- 261229 canon355_s4 USER_SLO3_V1: 사용자 행동 SLO 3칸 + boss_card 정본 4칸 정렬 ----------
# R-04: 공부 저장·음악 재생·투자 시세 최신성 — 이미 저장된 파일/DB만 읽는다(쓰기 0, 새 데몬·DB·타이머 0).
#       성공/실패 카운터가 없으면 0 대신 문자열 "UNKNOWN".  R-03: boss_card 1순위 지표를 정본 4칸으로 고정.
# 롤백: USER_SLO3_V1=0 → 이 블록(user_slo_3·boss_card 4칸 정렬)을 모두 건너뛴다(옛 출력 그대로).
_SLO3_DASH = HOME / ".hermes" / "services" / "runtime" / "dashboard"
_SLO3_STUDY_DB = _SLO3_DASH / "data" / "study_review.db"
_SLO3_HEALTH = STATE / "app_health.jsonl"
_SLO3_MUSIC = pathlib.Path("/mnt/nas_10tb/hermes/99_시스템_운영_백업/musewave")
_SLO3_INV = (("invest_state.json", "updated"), ("invest_market.json", "updated"),
             ("data/watchlist_snapshot.json", "generated_at"), ("data/invest_precalc_snapshot.json", "generated_at"))
_SLO3_KST = datetime.timezone(datetime.timedelta(hours=9))
_SLO3_UNK = "UNKNOWN"


def _user_slo3_on() -> bool:
    return os.environ.get("USER_SLO3_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _slo3_ts(ts):
    """ISO 시각 → (KST ISO, epoch). 못 읽으면 (None, None). naive 는 KST."""
    try:
        dt = datetime.datetime.fromisoformat(str(ts or "").strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_SLO3_KST)
        return dt.astimezone(_SLO3_KST).replace(microsecond=0).isoformat(), dt.timestamp()
    except Exception:  # noqa: BLE001
        return None, None


def _slo3_health():
    """state/app_health.jsonl 24h: 앱별 HTTP 성공/실패·마지막 시각."""
    out = {}
    try:
        cut = time.time() - 86400
        for line in _SLO3_HEALTH.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            iso, ep = _slo3_ts(rec.get("ts"))
            if ep is None or ep < cut:
                continue
            for name, r in (rec.get("results") or {}).items():
                if not isinstance(r, dict):
                    continue
                a = out.setdefault(name, {"success": 0, "failure": 0, "latest_at": _SLO3_UNK, "_ep": None})
                a["success" if r.get("code") == 200 else "failure"] += 1
                if a["_ep"] is None or ep > a["_ep"]:
                    a["_ep"], a["latest_at"] = ep, iso
        for a in out.values():
            a.pop("_ep", None)
    except Exception:  # noqa: BLE001
        pass
    return out


# 261230 SLOT2: user_slo_3 성공/실패 UNKNOWN 해소 — 새 DB·새 데몬·새 로그 0.
#   기존 저장/재생/시세 산출물(study_attempts·study_wrong_notes·study_review.db·
#   music_play_history*·invest_* 스냅샷)의 실제 이벤트에서 24h 성공/실패를 센다.
#   시세 신선도는 watchlist 50분 TTL 대신 투자 갱신 타이머 예약(07:50 Mon..Sat · 16:10 Mon..Fri +15분 유예)
#   기준으로 판정한다 — 장 마감 후 밤·주말을 오탐(stale)으로 보지 않는다.
_SLO3_STUDY_ATTEMPTS = _SLO3_DASH / "data" / "study_attempts.json"
_SLO3_STUDY_WRONG = _SLO3_DASH / "data" / "study_wrong_notes.json"
_SLO3_INV_GRACE_MIN = 15
_SLO3_WINDOW_S = 86400


def _slo3_events_24h():
    """24h 컷(epoch)."""
    return time.time() - _SLO3_WINDOW_S


def _slo3_inv_due(now_dt):
    """투자 시세 갱신 예약(invest-dashboard-refresh.timer Mon..Sat 07:50 · Mon..Fri 16:10 KST) 기준,
    +15분 유예를 두고 '지금까지 갱신돼 있어야 할' 가장 최근 예약 시각(aware datetime)."""
    ref = now_dt - datetime.timedelta(minutes=_SLO3_INV_GRACE_MIN)
    best = None
    for back in range(0, 5):
        d = (ref - datetime.timedelta(days=back)).date()
        wd = d.weekday()  # 0=월 … 5=토
        cands = []
        if wd <= 5:
            cands.append(datetime.datetime(d.year, d.month, d.day, 7, 50, tzinfo=_SLO3_KST))
        if wd <= 4:
            cands.append(datetime.datetime(d.year, d.month, d.day, 16, 10, tzinfo=_SLO3_KST))
        for c in cands:
            if c <= ref and (best is None or c > best):
                best = c
    return best


def _slo3_market_session(now_dt):
    """기존 정본 zr_modules.market_clock(휴장일·세션)으로 지금 개장 여부를 본다. 실패 시 None."""
    try:
        _sd = str(HOME / ".hermes" / "scripts")
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        from zr_modules import market_clock as _mc
        cal = _mc.load_calendar()
        return {"krx": bool(_mc.in_session(now_dt, "KRX", cal)),
                "us": bool(_mc.in_session(now_dt, "US", cal)),
                "mode": _mc.market_state(now_dt, cal)[0]}
    except Exception:  # noqa: BLE001
        return None


def _slo3_study(health):
    e = {"label": "공부 저장", "status": _SLO3_UNK, "success": _SLO3_UNK, "failure": _SLO3_UNK,
         "latest_at": _SLO3_UNK, "latest_age_s": _SLO3_UNK, "source": str(_SLO3_STUDY_DB)}
    d, best = {}, [None, None]
    cut = _slo3_events_24h()
    ev = {"attempts_saved_24h": 0, "wrong_notes_saved_24h": 0, "fsrs_updated_24h": 0, "sync_rows_24h": 0}
    try:
        import sqlite3
        if _SLO3_STUDY_DB.is_file():
            con = sqlite3.connect("file:%s?mode=ro" % _SLO3_STUDY_DB, uri=True, timeout=2)
            try:
                for t, c in (("wrong", "updated_at"), ("wrong", "last_ts"), ("fsrs_cards", "updated_at"), ("study_events", "ts")):
                    try:
                        row = con.execute("SELECT max(%s) FROM %s" % (c, t)).fetchone()
                    except Exception:  # noqa: BLE001
                        continue
                    iso, ep = _slo3_ts(row[0] if row else None)
                    if iso:
                        d["%s.%s" % (t, c)] = iso
                        if best[0] is None or ep > best[0]:
                            best = [ep, iso]
                for t in ("wrong", "fsrs_cards", "study_events"):
                    try:
                        n = con.execute("SELECT count(*) FROM %s" % t).fetchone()[0]
                        if isinstance(n, int) and n > 0:
                            d[t + "_rows"] = n
                    except Exception:  # noqa: BLE001
                        pass
                for _t, _evn in (("fsrs_cards", "fsrs_updated_24h"), ("sync_progress", "sync_rows_24h")):
                    try:
                        rows = con.execute("SELECT updated_at FROM %s WHERE updated_at IS NOT NULL" % _t).fetchall()
                    except Exception:  # noqa: BLE001
                        continue
                    ev[_evn] = sum(1 for (v,) in rows if (_slo3_ts(v)[1] or 0) >= cut)
            finally:
                con.close()
    except Exception as ex:  # noqa: BLE001
        d["db_error"] = str(ex)[:80]
    for _rel, _evn in ((_SLO3_STUDY_ATTEMPTS, "attempts_saved_24h"), (_SLO3_STUDY_WRONG, "wrong_notes_saved_24h")):
        try:
            _obj = json.loads(_rel.read_text(encoding="utf-8"))
            _items = _obj.get("items") if isinstance(_obj, dict) else None
            _vals = list(_items.values()) if isinstance(_items, dict) else (_items if isinstance(_items, list) else [])
            ev[_evn] = sum(1 for it in _vals if isinstance(it, dict) and (_slo3_ts(it.get("ts"))[1] or 0) >= cut)
        except Exception:  # noqa: BLE001
            pass
    if best[1]:
        e["latest_at"], e["latest_age_s"] = best[1], max(0, int(time.time() - best[0]))
    e["success"] = int(ev["attempts_saved_24h"] + ev["wrong_notes_saved_24h"] + ev["sync_rows_24h"])
    _hf = (health.get("공부") or {}).get("failure")
    e["failure"] = int(_hf) if isinstance(_hf, int) else 0
    e["success_basis"] = "실제 저장 기록 24h: 시도 %d + 오답노트 %d + 로컬동기화 %d (fsrs 갱신 %d)" % (
        ev["attempts_saved_24h"], ev["wrong_notes_saved_24h"], ev["sync_rows_24h"], ev["fsrs_updated_24h"])
    e["failure_basis"] = "app_health 공부 HTTP 비200 24h (저장 실패 전용 로그 없음)"
    e["status"] = "ok" if e["success"] > 0 else ("degraded" if e["failure"] > 0 else "idle")
    e["events_24h"] = ev
    e["db_max"] = d or _SLO3_UNK
    e["http_health_24h"] = health.get("공부", {"success": _SLO3_UNK, "failure": _SLO3_UNK, "latest_at": _SLO3_UNK})
    e["note"] = "성공 = 24h 실제 저장 기록(study_attempts·study_wrong_notes·sync_progress) · 실패 = app_health 공부 HTTP 비200 24h."
    return e


def _slo3_music(health):
    e = {"label": "음악 재생", "status": _SLO3_UNK, "success": _SLO3_UNK, "failure": _SLO3_UNK,
         "latest_at": _SLO3_UNK, "latest_age_s": _SLO3_UNK, "source": str(_SLO3_MUSIC)}
    d, best, bf = {}, [None, None], None
    cut = _slo3_events_24h()
    plays_24h = plays_all = 0
    try:
        files = []
        if _SLO3_MUSIC.is_dir():
            if (_SLO3_MUSIC / "music_play_history.json").is_file():
                files.append(_SLO3_MUSIC / "music_play_history.json")
            hd = _SLO3_MUSIC / "history_by_uid"
            if hd.is_dir():
                files.extend(sorted(hd.glob("*.json")))
        for f in files:
            try:
                obj = json.loads(f.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            iso, ep = _slo3_ts(obj.get("updated_at") if isinstance(obj, dict) else None)
            if iso and (best[0] is None or ep > best[0]):
                best, bf = [ep, iso], f.name
            for it in (obj.get("items") or []) if isinstance(obj, dict) else []:
                if not isinstance(it, dict):
                    continue
                plays_all += 1
                _ep = _slo3_ts(it.get("updated_at"))[1] or _slo3_ts(it.get("started_at"))[1]
                if _ep and _ep >= cut:
                    plays_24h += 1
        if files:
            d["history_files"] = len(files)
        if bf:
            d["latest_file"] = bf
    except Exception as ex:  # noqa: BLE001
        d["music_hist_error"] = str(ex)[:80]
    if best[1]:
        e["latest_at"], e["latest_age_s"] = best[1], max(0, int(time.time() - best[0]))
    e["success"] = int(plays_24h)
    _hf = (health.get("음악") or {}).get("failure")
    e["failure"] = int(_hf) if isinstance(_hf, int) else 0
    e["success_basis"] = "NAS 재생기록 항목 24h (전체 %d곡 재생기록)" % plays_all
    e["failure_basis"] = "app_health 음악 HTTP 비200 24h (재생 실패 전용 로그 없음)"
    e["status"] = "ok" if e["success"] > 0 else ("degraded" if e["failure"] > 0 else "idle")
    e["plays_24h"] = plays_24h
    e["plays_total"] = plays_all
    e["db_max"] = d or _SLO3_UNK
    e["http_health_24h"] = health.get("음악", {"success": _SLO3_UNK, "failure": _SLO3_UNK, "latest_at": _SLO3_UNK})
    e["note"] = "성공 = 24h 실제 재생기록(NAS music_play_history·history_by_uid) 항목 수 · 실패 = app_health 음악 HTTP 비200 24h."
    return e


def _slo3_invest():
    e = {"label": "투자 시세 최신성", "status": _SLO3_UNK, "success": _SLO3_UNK, "failure": _SLO3_UNK,
         "latest_at": _SLO3_UNK, "latest_age_s": _SLO3_UNK}
    d, best = {}, [None, None]
    ok_n = bad_n = 0
    for rel, fld in _SLO3_INV:
        try:
            obj = json.loads((_SLO3_DASH / rel).read_text(encoding="utf-8"))
            iso, ep = _slo3_ts(obj.get(fld) if isinstance(obj, dict) else None)
            if iso:
                d["%s.%s" % (rel, fld)] = iso
                if best[0] is None or ep > best[0]:
                    best = [ep, iso]
            if isinstance(obj, dict):
                errs = obj.get("errors")
                n_err = len(errs) if isinstance(errs, (list, tuple, dict)) else (1 if errs else 0)
                _bad = bool(n_err) or obj.get("ok") is False
                if _bad:
                    bad_n += 1
                    d["%s.errors" % rel] = n_err if n_err else "ok=false"
                else:
                    ok_n += 1
            if rel.endswith("watchlist_snapshot.json") and isinstance(obj, dict):
                if obj.get("data_as_of"):
                    d["watchlist.data_as_of"] = str(obj["data_as_of"])
                if isinstance(obj.get("ttl_minutes"), int):
                    d["watchlist.ttl_minutes"] = obj["ttl_minutes"]
        except Exception:  # noqa: BLE001
            bad_n += 1
            d["%s.read_error" % rel] = True
            continue
    now_dt = datetime.datetime.now(_SLO3_KST)
    if best[1]:
        e["latest_at"], e["latest_age_s"] = best[1], max(0, int(time.time() - best[0]))
    due = _slo3_inv_due(now_dt)
    sess = _slo3_market_session(now_dt)
    fresh = bool(best[0] is not None and (due is None or best[0] >= due.timestamp()))
    e["fresh"] = fresh
    e["within_ttl"] = fresh
    e["due_slot"] = due.isoformat() if due else _SLO3_UNK
    e["due_basis"] = "invest-dashboard-refresh.timer 07:50 Mon..Sat · 16:10 Mon..Fri +%d분 유예" % _SLO3_INV_GRACE_MIN
    e["market_session"] = sess or _SLO3_UNK
    e["status"] = "fresh" if fresh else "stale"
    e["success"] = int(ok_n)
    e["failure"] = int(bad_n)
    e["success_basis"] = "최신 시세 스냅샷 4종 중 오류 없음 %d종" % ok_n
    e["failure_basis"] = "최신 시세 스냅샷 4종 중 errors/ok=false %d종" % bad_n
    e["sources"] = d or _SLO3_UNK
    e["note"] = "성공/실패 = 최신 시세 스냅샷 4종(invest_state·invest_market·watchlist·precalc)의 errors 기준. 신선도는 타이머 예약(07:50·16:10+15분) 기준이라 장외에 오탐 없음."
    return e


def build_user_slo_3(out=None):
    """R-04 사용자 행동 SLO 3칸(읽기 전용). 없으면 0 대신 UNKNOWN."""
    h = _slo3_health()
    return {"schema": "user_slo_3_v1", "flag": "USER_SLO3_V1", "read_only": True, "ok": True,
            "generated_at": _now_iso(), "missing_policy": "카운터·시각이 없으면 0 대신 UNKNOWN",
            "apps": {"study_save": _slo3_study(h), "music_play": _slo3_music(h), "invest_quote_fresh": _slo3_invest()}}


def _build_canon4(out):
    """R-03 정본 4칸(유효완료·하루 뒤 재검사 실패·고스트 반납률·토큰 미확인 비율) + boss_card 1줄 정렬."""
    out = out if isinstance(out, dict) else {}
    vdc = out.get("valid_done_canon") if isinstance(out.get("valid_done_canon"), dict) else {}
    rck = vdc.get("recheck") if isinstance(vdc.get("recheck"), dict) else {}
    iu = lambda v: v if isinstance(v, int) and not isinstance(v, bool) else _SLO3_UNK  # noqa: E731
    valid, total, rf = iu(vdc.get("valid_done")), iu(vdc.get("total_24h")), iu(rck.get("실패"))
    vp = round(valid / total * 100.0, 1) if (isinstance(valid, int) and isinstance(total, int) and total > 0) else _SLO3_UNK
    bus = out.get("recent_team_bus_15") if isinstance(out.get("recent_team_bus_15"), list) else []
    gn = sum(1 for b in bus if isinstance(b, dict) and b.get("from") == "ghost_claim_guard" and "반납" in str(b.get("msg") or ""))
    gt = len(bus)
    gp = round(gn / gt * 100.0, 1) if gt > 0 else _SLO3_UNK
    st = out.get("stats_layer") if isinstance(out.get("stats_layer"), dict) else {}
    tok, tn = (st.get("token_status") if isinstance(st.get("token_status"), dict) else {}), iu(st.get("n"))
    tu = iu(tok.get("UNKNOWN"))
    tp = round(tu / tn * 100.0, 1) if (isinstance(tu, int) and isinstance(tn, int) and tn > 0) else _SLO3_UNK
    fv = lambda v: "미확인" if v == _SLO3_UNK else str(v)  # noqa: E731
    fp = lambda p: "미확인" if not isinstance(p, (int, float)) or isinstance(p, bool) else "%s%%" % p  # noqa: E731
    tok_txt = "%s/%s(%s)" % (fv(tu), fv(tn), fp(tp)) if tp != _SLO3_UNK else "미확인"
    gtxt = ("%s/%s" % (fv(gn), fv(gt))) if gt > 0 else "미확인/미확인"
    line = ("유효완료 %s/%s(%s) · 하루 뒤 재검사 실패 %s · 고스트 반납률 %s(%s) · 토큰 미확인 %s"
            % (fv(valid), fv(total), fp(vp), fv(rf), gtxt, fp(gp), tok_txt))
    cells = {"valid_done": {"value": valid, "total": total, "pct": vp,
                            "install": iu((vdc.get("buckets") or {}).get("설치 완료")),
                            "reuse": iu((vdc.get("buckets") or {}).get("재사용"))},
             "recheck_fail": {"value": rf},
             "ghost_return_rate": {"count": gn if gt else _SLO3_UNK, "total": gt or _SLO3_UNK, "pct": gp,
                                   "rule": "recent_team_bus_15 중 ghost_claim_guard 반납 메시지 비율"},
             "token_unknown": {"count": tu, "total": tn, "pct": tp}}
    c4 = {"schema": "boss_card_canon4_v1", "ok": True, "cells": cells, "line": line,
          "aligned": False, "card_line": None,
          "checked": {"valid_done_matches_canon": valid == iu(vdc.get("valid_done")),
                      "recheck_fail_matches_canon": rf == iu(rck.get("실패")),
                      "token_unknown_matches_stats": tu == iu(tok.get("UNKNOWN"))}}
    c4["ok"] = all(c4["checked"].values())
    bc = out.get("boss_card_3line") if isinstance(out.get("boss_card_3line"), dict) else None
    if bc and bc.get("ok") and isinstance(bc.get("lines"), list) and len(bc["lines"]) == 3:
        old = str(bc["lines"][0])
        tail = old.split(" — ", 1)[1] if " — " in old else ""
        tail = re.sub(r"(?:^| · )지난 하루 완료 \d+건", "", tail).strip(" ·")
        nl = "① 좋아진 숫자: " + line + (" — " + tail if tail else "")
        bc["lines"][0] = nl
        if isinstance(bc.get("text"), str) and bc["text"]:
            tl = bc["text"].splitlines()
            if tl:
                tl[0] = nl
                bc["text"] = "\n".join(tl)
        c4["card_line"] = nl
        c4["aligned"] = all(k in nl for k in ("유효완료", "하루 뒤 재검사 실패", "고스트 반납률", "토큰 미확인"))
    if bc is not None:
        bc["canon4"] = c4
    out["boss_card_canon4"] = c4
    return c4


# ---------- 261228 NAS_RESCAN_V1: NAS 구조 재스캔·깨진 참조 → 5분 스냅샷에 얇게 연결 ----------
# 출처: CODEPACK_NAS_RESCAN_PROPAGATE_20261228 (nas_rescan_diff_pack.py · 순수 stdlib 읽기 전용).
# 기본 ON · 롤백: NAS_RESCAN_V1=0 → 섹션·상황판 줄·슬림 필드 모두 건너뛴다(옛 출력과 동일).
# 새 데몬/타이머/DB 0 — 기존 5분 스냅샷 코어(drive_box_0token_sync.sh → 이 파일)를 그대로 탄다.
# 캐시: state/nas_rescan_latest.json · TTL 기본 6h(NAS_RESCAN_TTL_SEC) — 만료 시에만 재스캔(timeout 90s).
_NAS_RESCAN_SCRIPT = HOME / ".hermes" / "scripts" / "nas_rescan_diff_pack.py"
_NAS_RESCAN_STATE = STATE / "nas_rescan_latest.json"
_NAS_RESCAN_TTL_SEC = 21600
_NAS_RESCAN_TIMEOUT_SEC = 90

# ---------- 261231-688 NAS_EVIDENCE_SSOT_V1: NAS 증거 단일 소유처(SSOT)·TTL<=3600 고정·STALE 명시 ----------
# 롤백: ENV NAS_EVIDENCE_SSOT_V1=0 (1초 즉시 복구 · delete=0)
_NAS_EVIDENCE_SSOT_PATH = STATE / "nas_rescan_latest.json"
_NAS_EVIDENCE_TTL_MAX = 3600
_NAS_EVIDENCE_TTL_DEFAULT = 1800
_NAS_TEST_SAMPLE_SRC_MARKERS = (
    "selftest", "self_test", "self-test", "_e2e", "/tests/", "/test_", "test_",
    "regression_packs", "draft", "fixture", "canary", "probe_", "triage",
    "lf_home_assets_and_docs", "lf_life_today", "nas_rescan_diff_pack",
)


def _nas_evidence_ssot_on() -> bool:
    return os.environ.get("NAS_EVIDENCE_SSOT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _nas_is_test_sample_ref(src: str, excerpt: str = "") -> bool:
    s = str(src or "").lower()
    e = str(excerpt or "")
    for m in _NAS_TEST_SAMPLE_SRC_MARKERS:
        if m in s:
            return True
    for m in ("assert", "doc_id=", "SearchRecord(", '"ref":', "'ref':", "canary"):
        if m in e:
            return True
    return False


def _nas_ssot_fields(out: dict, cached: dict, cache_age_s=None) -> dict:
    """SSOT 경로·TTL·STALE 명시 + concrete_broken 을 시험/샘플 vs 실운영으로 분리 표기."""
    refs = cached.get("refs") if isinstance(cached.get("refs"), dict) else {}
    cls = cached.get("classified") if isinstance(cached.get("classified"), dict) else {}
    out["ssot_path"] = str(_NAS_EVIDENCE_SSOT_PATH)
    out["ttl_sec"] = _nas_ttl_sec()
    out["stale"] = bool(cache_age_s is not None and cache_age_s > _nas_ttl_sec())
    _broken = refs.get("broken") if isinstance(refs.get("broken"), list) else []
    _by_path = {str(b.get("path") or ""): b for b in _broken if isinstance(b, dict)}
    _live, _testish = [], []
    for _x in (cls.get("concrete") or []):
        if not isinstance(_x, dict):
            continue
        _p = _x.get("path")
        _srcs = [str(s) for s in (_x.get("sources") or [])]
        _b = _by_path.get(str(_p or "")) or {}
        _ex = " ".join(str(h.get("excerpt") or "") for h in (_b.get("hits") or [])[:2] if isinstance(h, dict))
        _is_test = bool(_srcs) and all(_nas_is_test_sample_ref(s, _ex) for s in _srcs)
        (_testish if _is_test else _live).append(_p)
    out["concrete_broken_total_count"] = cls.get("concrete_count")
    out["concrete_broken_live_count"] = len(_live)
    out["concrete_broken_test_count"] = len(_testish)
    out["concrete_broken_live"] = _live[:10]
    out["concrete_broken_test"] = _testish[:10]
    out["concrete_broken_count"] = len(_live)
    return out


def _nas_rescan_on() -> bool:
    return os.environ.get("NAS_RESCAN_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _nas_ttl_sec() -> int:
    try:
        v = int(os.environ.get("NAS_RESCAN_TTL_SEC", str(_NAS_RESCAN_TTL_SEC)) or _NAS_RESCAN_TTL_SEC)
        if v <= 0:
            v = _NAS_RESCAN_TTL_SEC
    except (TypeError, ValueError):
        v = _NAS_RESCAN_TTL_SEC
    if _nas_evidence_ssot_on():
        v = min(v, _NAS_EVIDENCE_TTL_MAX, _NAS_EVIDENCE_TTL_DEFAULT)
    return v


def _nas_compact_from_cache(cached: dict, cache_age_s=None) -> dict:
    """캐시 파일(nas_rescan_latest.json)에서 작은 요약만 뽑는다(스캔 0)."""
    tree = cached.get("tree") if isinstance(cached.get("tree"), dict) else {}
    refs = cached.get("refs") if isinstance(cached.get("refs"), dict) else {}
    cls = cached.get("classified") if isinstance(cached.get("classified"), dict) else {}
    diff = cached.get("diff") if isinstance(cached.get("diff"), dict) else None
    out = {
        "schema": "NAS_RESCAN_SUMMARY_V1",
        "status": cached.get("status", "ok"),
        "generated_at": tree.get("generated_at"),
        "refreshed": False,
        "cache_age_s": cache_age_s,
        "dir_count": tree.get("dir_count", 0),
        "missing_roots": tree.get("missing_roots", []),
        "truncated": bool(tree.get("truncated")),
        "skipped_forbidden_count": len(tree.get("skipped_forbidden") or []),
        "diff_summary": (
            {k: diff.get(k) for k in ("added_count", "removed_count", "unchanged_count")}
            if isinstance(diff, dict) else None
        ),
        "broken_ref_count": refs.get("broken_count"),
        "concrete_broken_count": cls.get("concrete_count"),
        "placeholder_broken_count": cls.get("placeholder_count"),
        "nonlive_broken_count": cls.get("nonlive_count"),
        "concrete_broken": (cls.get("concrete") or [])[:10],
        "out_path": str(_NAS_RESCAN_STATE),
    }
    if _nas_evidence_ssot_on():
        out = _nas_ssot_fields(out, cached, cache_age_s=cache_age_s)
    return out


def build_nas_structure(dry_run: bool = False) -> dict:
    """NAS 구조 재스캔 요약 — 읽기 전용. 실패해도 스냅샷은 계속(ok=False만 기록)."""
    if not _nas_rescan_on():
        return {}
    if dry_run:
        try:
            cached = json.loads(_NAS_RESCAN_STATE.read_text(encoding="utf-8"))
            age = round(max(0.0, time.time() - _NAS_RESCAN_STATE.stat().st_mtime), 1)
            out = _nas_compact_from_cache(cached, cache_age_s=age)
            out["ok"] = True
            out["dry_run"] = True
            return out
        except Exception:  # noqa: BLE001
            return {"ok": False, "reason": "no_cache", "dry_run": True}
    if not _NAS_RESCAN_SCRIPT.is_file():
        return {"ok": False, "error": "nas_rescan_script_missing"}
    cmd = [sys.executable, str(_NAS_RESCAN_SCRIPT), "--defaults", "--baseline", "auto",
           "--out", str(_NAS_RESCAN_STATE), "--refresh-ttl", str(_nas_ttl_sec())]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=_NAS_RESCAN_TIMEOUT_SEC)
        if proc.returncode != 0:
            return {"ok": False, "error": f"rc={proc.returncode}", "tail": (proc.stderr or proc.stdout or "")[-200:]}
        summary = json.loads(proc.stdout)
        if not isinstance(summary, dict):
            return {"ok": False, "error": "bad_summary"}
        summary["ok"] = True
        if _nas_evidence_ssot_on():
            try:
                _c = json.loads(_NAS_RESCAN_STATE.read_text(encoding="utf-8"))
                _age = round(max(0.0, time.time() - _NAS_RESCAN_STATE.stat().st_mtime), 1)
                summary = _nas_ssot_fields(summary, _c, cache_age_s=_age)
            except Exception:  # noqa: BLE001
                summary.setdefault("ssot_path", str(_NAS_EVIDENCE_SSOT_PATH))
                summary.setdefault("ttl_sec", _nas_ttl_sec())
        return summary
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"timeout>{_NAS_RESCAN_TIMEOUT_SEC}s"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:120]}


# ---------- 261228 DAY_N_TREND_V1 (구조개선-25): 7일 무인 Day-0 기준선 대비 추세 비교·경고 배선 ----------
# Day-0 = 2026-12-28 15:03~15:06 KST 실측(backups/pickle_3/261228_7day_autonomous_day0_report.md):
#   CPU PSI some avg300 18.96 · 24h 완료 78건 · 유령점유 1건 · load1 2.89
# 산출: state/day_n_trend.json (날짜별 1칸씩 최근 14일) + 스냅샷 day_n_trend 섹션 + 상황판 1줄.
# 경고 임계(초과 시 warnings + ntfy_core_push.push_notice 피드 배선 — 쿨다운·중복차단은 정본에 위임):
#   CPU PSI some avg300 >= 25.0 (Day-0 체크리스트 8번) · 유령점유 >= 2 (Day-0 1 → +1 초과) ·
#   24h 완료가 Day-0 78건 대비 -30% 이상 급감
# 롤백: DAY_N_TREND_V1=0 → 계산·저장·상황판 줄·경고 모두 건너뛴다(옛 출력과 동일).
# 261228 DAY_N_GHOST_REAL_V1 (기본 1 · =0 1초 롤백): day_n_trend 의 ghost 는 마지막 daily_scorecard 스냅샷
#   (daily_scorecard_core5.json — booster_control reality 값이 최대 수시간 고정)이 아니라
#   state/ghost_claim_guard.json 의 실시간 잔존 유령 수(ghost_count)를 쓴다. 스냅샷 값은 별도 필드 ghost_cum
#   (누적/스냅샷)으로 보존하고 GHOST_HIGH 경고는 실시간 잔존(ghost_real) 기준으로만 낸다.
#   ghost_claim_guard.json 이 없으면 옛 스냅샷으로 fail-open.
_DAYN_BASELINE = STATE / "autonomy_day0_baseline.json"
_DAYN_TREND = STATE / "day_n_trend.json"
_DAYN_PSI_CPU = "/proc/pressure/cpu"
_DAYN_CORE5 = STATE / "daily_scorecard_core5.json"
_DAYN_SCORECARD = STATE / "autonomy_7day_scorecard.json"
_DAYN_KEEP_DAYS = 14
_DAYN_DEFAULTS = {
    "schema": "autonomy_day0_baseline.v1",
    "day0_date": "2026-12-28",
    "taken_at": "2026-12-28T15:06:00+09:00",
    "source": "261228_7day_autonomous_day0_report.md (12-28 15:03~15:06 KST 실측)",
    "cpu_psi_avg300": 18.96,
    "cpu_psi_avg10": 0.86,
    "done_24h": 78,
    "ghost": 1,
    "load1": 2.89,
    "thresholds": {"cpu_psi_avg300": 25.0, "ghost": 2, "done_drop_pct": 30.0},
}


def _dayn_on() -> bool:
    return os.environ.get("DAY_N_TREND_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _dayn_psi_cpu(avg: str = "avg300"):
    """'/proc/pressure/cpu' some 줄에서 avg10|avg60|avg300 읽기(읽기 전용)."""
    try:
        for ln in pathlib.Path(_DAYN_PSI_CPU).read_text(encoding="utf-8").splitlines():
            if ln.startswith("some"):
                m = re.search(r"\b%s=([0-9.]+)" % re.escape(avg), ln)
                if m:
                    return round(float(m.group(1)), 2)
    except Exception:  # noqa: BLE001
        pass
    return None


def _dayn_baseline(dry_run: bool = False) -> dict:
    """Day-0 기준선 읽기. 파일이 없으면 12-28 15:06 리포트 실측값을 시드(기본값)로 삼는다."""
    try:
        d = json.loads(_DAYN_BASELINE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("baseline"), dict):
            return d["baseline"]
    except Exception:  # noqa: BLE001
        pass
    if not dry_run:
        try:
            _write_out(_DAYN_BASELINE, json.dumps({"schema": "autonomy_day0_baseline_seed.v1",
                                                   "baseline": _DAYN_DEFAULTS}, ensure_ascii=False, indent=1))
        except Exception:  # noqa: BLE001
            pass
    return dict(_DAYN_DEFAULTS)


def _dayn_ghost_now():
    """daily_scorecard_core5.json 최신 날짜의 유령점유(ghost) → (ghost, date, verdict)."""
    try:
        d = json.loads(_DAYN_CORE5.read_text(encoding="utf-8"))
        days = [x for x in (d.get("days") or []) if isinstance(x, dict)]
        if days:
            g = days[-1].get("ghost") if isinstance(days[-1].get("ghost"), dict) else {}
            gh = g.get("ghost")
            gh_v = int(gh) if isinstance(gh, (int, float)) and not isinstance(gh, bool) else None
            return gh_v, days[-1].get("date"), g.get("verdict")
    except Exception:  # noqa: BLE001
        pass
    return None, None, None


def _dayn_ghost_real_on() -> bool:
    """261228 DAY_N_GHOST_REAL_V1 (기본 1 · =0 롤백): 실시간 잔존 유령 수 사용 여부."""
    v = os.environ.get("DAY_N_GHOST_REAL_V1")
    if v is None or not str(v).strip():
        return True
    return str(v).strip().lower() not in ("0", "false", "off", "no")


def _dayn_ghost_guard_now():
    """state/ghost_claim_guard.json 의 실시간 잔존 유령 수 → (ghost_count, ts, scanned). 읽기 전용."""
    try:
        p = _DAYN_CORE5.parent / "ghost_claim_guard.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            gh = d.get("ghost_count")
            if isinstance(gh, (int, float)) and not isinstance(gh, bool):
                return int(gh), d.get("ts"), d.get("scanned")
    except Exception:  # noqa: BLE001
        pass
    return None, None, None


def _dayn_base0_on() -> bool:
    """261229 DAY_N_BASE0_LABEL_V1 (기본 1 · =0 1초 롤백): Day-0 기준일 당일을 Day-0 으로 센다.

    7일 성적표 window.day_n 은 7일 창(12-28~01-03)을 1..7 로 세므로 기준선 day0_date(12-28) 당일이
    Day-1 이 되어 라벨이 한 칸 어긋났다(Day-0 이력 없음·12-29 가 Day-2). 기준일과의 날짜 차이(0부터)를 쓴다.
    """
    return str(os.environ.get("DAY_N_BASE0_LABEL_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _dayn_day_n(baseline: dict, now_ts: float) -> int:
    """Day-0 기준선 날짜(day0_date)로부터 경과 일수 = Day-N (Day-0 = 기준일 당일, 12-28 → Day-0, 12-29 → Day-1).

    DAY_N_BASE0_LABEL_V1=0 롤백 시 옛 동작(scorecard window.day_n 1..7 우선, fallback +1).
    """
    if _dayn_base0_on():
        try:
            d0 = datetime.date.fromisoformat(str(baseline.get("day0_date")))
            return max(0, (datetime.datetime.fromtimestamp(now_ts).date() - d0).days)
        except Exception:  # noqa: BLE001
            return 0
    try:
        sc = json.loads(_DAYN_SCORECARD.read_text(encoding="utf-8"))
        dn = (sc.get("window") or {}).get("day_n")
        if isinstance(dn, int) and dn >= 1:
            return dn
    except Exception:  # noqa: BLE001
        pass
    try:
        d0 = datetime.date.fromisoformat(str(baseline.get("day0_date")))
        return max(1, (datetime.datetime.fromtimestamp(now_ts).date() - d0).days + 1)
    except Exception:  # noqa: BLE001
        return 1


def _dayn_num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def build_day_n_trend(out: dict | None = None, now: float | None = None, dry_run: bool = False) -> dict:
    """Day-0 기준선 대비 CPU PSI·완료량·유령점유 증감 1줄 요약 + 경고 임계 초과 시 경고 배선."""
    if not _dayn_on():
        return {}
    now_ts = time.time() if now is None else float(now)
    base = _dayn_baseline(dry_run=dry_run)
    thr = base.get("thresholds") if isinstance(base.get("thresholds"), dict) else {}
    out = out if isinstance(out, dict) else {}
    td = out.get("throughput_delta") if isinstance(out.get("throughput_delta"), dict) else {}
    done_cur = td.get("done_24h") if isinstance(td.get("done_24h"), int) and not isinstance(td.get("done_24h"), bool) else None
    if done_cur is None:
        try:
            sc = json.loads(_DAYN_SCORECARD.read_text(encoding="utf-8"))
            dh = sc.get("daily_history") or []
            if dh and isinstance(dh[-1], dict) and isinstance(dh[-1].get("done_24h"), int):
                done_cur = dh[-1]["done_24h"]
        except Exception:  # noqa: BLE001
            pass
    psi300 = _dayn_psi_cpu("avg300")
    ghost_snap, ghost_date, ghost_verdict = _dayn_ghost_now()
    ghost_real_on = _dayn_ghost_real_on()
    ghost_real = ghost_cum = ghost_real_ts = ghost_real_scanned = ghost_real_src = None
    if ghost_real_on:
        # 실시간 잔존(ghost_claim_guard.ghost_count)과 스냅샷(ghost_cum)을 분리 — GHOST_HIGH 는 실시간 기준.
        ghost_cum = ghost_snap
        ghost_real, ghost_real_ts, ghost_real_scanned = _dayn_ghost_guard_now()
        if ghost_real is None:
            ghost_real, ghost_real_src = ghost_snap, "daily_scorecard_core5_fallback"
        else:
            ghost_real_src = "ghost_claim_guard"
        ghost_cur = ghost_real
    else:
        ghost_cur = ghost_snap

    b_psi = _dayn_num(base.get("cpu_psi_avg300"))
    b_done = _dayn_num(base.get("done_24h"))
    b_ghost = _dayn_num(base.get("ghost"))
    psi_delta = round(psi300 - b_psi, 2) if psi300 is not None and b_psi is not None else None
    done_pct = (round((done_cur - b_done) * 100.0 / b_done, 1)
                if done_cur is not None and b_done not in (None, 0) else None)
    ghost_delta = (int(ghost_cur - b_ghost) if ghost_cur is not None and b_ghost is not None else None)

    t_psi = _dayn_num(thr.get("cpu_psi_avg300")) or 25.0
    t_ghost = _dayn_num(thr.get("ghost")) or 2.0
    t_drop = _dayn_num(thr.get("done_drop_pct")) or 30.0
    warnings = []
    if psi300 is not None and psi300 >= t_psi:
        warnings.append("CPU_PSI_HIGH avg300=%.2f>=%.1f" % (psi300, t_psi))
    if ghost_cur is not None and ghost_cur >= t_ghost:
        warnings.append("GHOST_HIGH ghost=%d>=%d" % (ghost_cur, int(t_ghost)))
    if done_cur is not None and done_pct is not None and done_pct <= -t_drop:
        warnings.append("DONE_DROP 24h=%d (%+.1f%% vs Day-0 %d)" % (done_cur, done_pct, int(b_done)))

    day_n = _dayn_day_n(base, now_ts)
    def _fmt(v, suf=""):
        return "?" if v is None else ("%s%s" % (v, suf))
    psi_txt = "%s→%s" % (_fmt(base.get("cpu_psi_avg300")), _fmt(psi300))
    if psi_delta is not None:
        psi_txt += " (%+.2f)" % psi_delta
    done_txt = "%s→%s" % (_fmt(base.get("done_24h")), _fmt(done_cur))
    if done_pct is not None:
        done_txt += " (%+.1f%%)" % done_pct
    ghost_txt = "%s→%s" % (_fmt(base.get("ghost")), _fmt(ghost_cur))
    if ghost_delta is not None:
        ghost_txt += " (%+d)" % ghost_delta
    if ghost_real_on and ghost_cum is not None and ghost_cum != ghost_cur:
        ghost_txt += " · 누적 %s" % _fmt(ghost_cum)
    tail_txt = ("경고 %d건: %s" % (len(warnings), " · ".join(warnings)))
    if not warnings:
        tail_txt = "경고 없음"
    one_line = "Day-%d(Day-0 %s 대비): CPU PSI avg300 %s · 완료 %s · 유령점유 %s · %s" % (
        day_n, str(base.get("day0_date") or "?")[5:], psi_txt, done_txt, ghost_txt, tail_txt)

    date_key = datetime.datetime.fromtimestamp(now_ts).strftime("%Y-%m-%d")
    days: dict = {}
    try:
        old = json.loads(_DAYN_TREND.read_text(encoding="utf-8"))
        if isinstance(old, dict) and isinstance(old.get("days"), dict):
            days = {str(k): v for k, v in old["days"].items() if isinstance(v, dict)}
    except Exception:  # noqa: BLE001
        days = {}
    if _dayn_base0_on() and days:
        # 261229 DAY_N_BASE0_LABEL_V1: 옛 라벨로 기록된 과거 이력(12-28=Day-1)도 기준일 차이(0부터)로 자가정정
        try:
            _d0n = datetime.date.fromisoformat(str(base.get("day0_date")))
            for _k, _v in days.items():
                try:
                    _v["day_n"] = max(0, (datetime.date.fromisoformat(str(_k)[:10]) - _d0n).days)
                except Exception:  # noqa: BLE001
                    pass
        except Exception:  # noqa: BLE001
            pass
    day_row = {"date": date_key, "day_n": day_n, "cpu_psi_avg300": psi300, "done_24h": done_cur,
               "ghost": ghost_cur, "warnings": len(warnings)}
    if ghost_real_on:
        day_row.update({"ghost_real": ghost_real, "ghost_cum": ghost_cum})
    days[date_key] = day_row
    for k in sorted(days)[:-_DAYN_KEEP_DAYS]:
        days.pop(k, None)

    alert_wiring = {"wired": False, "reason": "no_warning"}
    if warnings and not dry_run:
        try:
            _sd = str(pathlib.Path(__file__).resolve().parent)
            if _sd not in sys.path:
                sys.path.insert(0, _sd)
            import ntfy_core_push as _ncp
            _r = _ncp.push_notice("day_n_trend", "7일 무인 Day-N 경고", one_line,
                                  dedup_key="day_n_trend", gap_min=240, again_hours=12)
            alert_wiring = {"wired": bool(_r.get("ok")),
                            "reason": str(_r.get("reason") or ("sent" if _r.get("sent") else "feed"))}
        except Exception as e:  # noqa: BLE001
            alert_wiring = {"wired": False, "reason": str(e)[:80]}
    elif warnings:
        alert_wiring = {"wired": False, "reason": "dry_run"}

    res = {
        "ok": True,
        "version": "DAY_N_TREND_V1",
        "generated_at": _now_iso(),
        "day_n": day_n,
        "baseline": {"day0_date": base.get("day0_date"), "cpu_psi_avg300": base.get("cpu_psi_avg300"),
                     "done_24h": base.get("done_24h"), "ghost": base.get("ghost")},
        "current": {"cpu_psi_avg300": psi300, "done_24h": done_cur, "ghost": ghost_cur,
                    "ghost_date": ghost_date, "ghost_verdict": ghost_verdict},
        "delta": {"cpu_psi_avg300": psi_delta, "done_pct": done_pct, "ghost": ghost_delta},
        "thresholds": {"cpu_psi_avg300": t_psi, "ghost": t_ghost, "done_drop_pct": t_drop},
        "warnings": warnings,
        "alert": bool(warnings),
        "alert_wiring": alert_wiring,
        "one_line": one_line,
        "days": days,
    }
    if ghost_real_on:
        res["ghost_real_v1"] = True
        res["current"].update({"ghost_real": ghost_real, "ghost_cum": ghost_cum,
                               "ghost_real_source": ghost_real_src, "ghost_real_ts": ghost_real_ts,
                               "ghost_real_scanned": ghost_real_scanned,
                               "ghost_cum_source": "daily_scorecard_core5"})
        res["delta"]["ghost_real"] = ghost_delta
    if not dry_run:
        try:
            _write_out(_DAYN_TREND, json.dumps(res, ensure_ascii=False, indent=1))
        except Exception:  # noqa: BLE001
            pass
    return res


def _write_out(path: pathlib.Path, text: str) -> None:
    """ZERO_TOKEN_POLL_REPLACE_V1 기본: flock + tmp(fsync) + os.replace 원자 기록. =0 이면 옛 write_text."""
    if not _ztpr_on():
        path.write_text(text, encoding="utf-8")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(_OPS8_LOCK, "a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        dfd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
        fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _ops_fm(text: str) -> dict:
    m = re.match(r"^\ufeff?---\r?\n(.*?)\r?\n---", text or "", re.S)
    d: dict = {}
    if not m:
        return d
    for ln in m.group(1).splitlines():
        if ":" not in ln or ln[:1] in (" ", "\t", "-"):
            continue
        k, v = ln.split(":", 1)
        d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def _ops_ticket_id(p):
    if os.getenv('DIAG_FM_ID_FIX_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no'):
        try:
            fm = _ops_fm(p.read_text(encoding='utf-8', errors='replace'))
            tid = str(fm.get('id') or fm.get('ticket_id') or '').strip()
            if tid:
                return tid
        except Exception:
            pass
    stem = p.stem
    if stem.startswith('auto_') and len(stem.split('_')) > 1:
        return stem.split('_')[1]
    return stem.split('_')[0]


def _ops_iso_to_ts(v):
    try:
        return datetime.datetime.fromisoformat(str(v).strip()).timestamp()
    except Exception:
        return None


def _ops_walk_md(folder: pathlib.Path, exclude_top=()):
    out = []
    if not folder.is_dir():
        return out
    for root, dirs, files in os.walk(folder):
        try:
            rel_root = pathlib.Path(root).relative_to(folder)
            if rel_root.parts and rel_root.parts[0] in exclude_top:
                dirs[:] = []
                continue
        except ValueError:
            pass
        for fn in files:
            if fn.endswith(".md") and ".bak" not in fn:
                out.append(pathlib.Path(root) / fn)
    return out


def _ops_read_head(p, n=12000) -> str:
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return f.read(n)
    except OSError:
        return ""


def build_ops_8_indicators(qbase: pathlib.Path | None = None, worker_dir: pathlib.Path | None = None,
                           now: float | None = None) -> dict:
    """8대 결정론 지표 (LLM 0 · 순수 stdlib · 로컬 읽기 전용)."""
    qb = qbase or QBASE
    wd = worker_dir or WORKER_STATUS
    now_ts = time.time() if now is None else float(now)

    # 1) 승인 대기: 오픈 ask + 승인/결정 대기 티켓 수와 경과 시간
    try:
        open_asks = int((_redis("LLEN", "team:ask:open") or "0").strip() or 0)
    except Exception:
        open_asks = None
    approval = []
    wait_dir = qb / "대기"
    for p in sorted(wait_dir.glob("*.md")) if wait_dir.is_dir() else []:
        if ".bak" in p.name:
            continue
        fm = _ops_fm(_ops_read_head(p, 3000))
        hit = (bool(fm.get("decision_owner"))
               or str(fm.get("wait_human", "")).lower() in ("1", "true", "yes", "y")
               or bool(fm.get("hq_hold")) or bool(fm.get("hold_reason"))
               or "승인" in str(fm.get("blocked_reason", ""))
               or "결정 대기" in str(fm.get("blocked_reason", "")))
        if hit:
            ts = _ops_iso_to_ts(fm.get("assigned_at") or fm.get("claimed_at") or fm.get("created"))
            if ts is None:
                try:
                    ts = p.stat().st_mtime
                except OSError:
                    ts = now_ts
            elapsed_min = round(max(0.0, (now_ts - ts) / 60), 1)
            row = {"id": fm.get("id") or p.stem, "elapsed_min": elapsed_min}
            if _snap_local_readonly_fallback_on():
                row["escalated"] = elapsed_min > 1440.0
            approval.append(row)
    approval.sort(key=lambda x: -x["elapsed_min"])
    i1 = {"open_asks": open_asks, "approval_tickets": len(approval),
          "oldest_min": approval[0]["elapsed_min"] if approval else 0,
          "oldest_id": approval[0]["id"] if approval else ""}
    if _snap_local_readonly_fallback_on():
        esc_items = [x for x in approval if x.get("escalated") is True]
        i1["threshold_min"] = 1440
        i1["escalated"] = len(esc_items) > 0
        i1["escalated_count"] = len(esc_items)
        i1["escalated_ids"] = [x["id"] for x in esc_items]
        i1["items"] = approval

    # 2) 오래된 티켓: 대기 >120분 / 진행중 >30분 무갱신
    stale_w, stale_d = [], []
    for p in sorted(wait_dir.glob("*.md")) if wait_dir.is_dir() else []:
        if ".bak" in p.name:
            continue
        try:
            age = (now_ts - p.stat().st_mtime) / 60
        except OSError:
            continue
        if age > _OPS8_WAIT_OLD_MIN:
            stale_w.append({"id": _ops_ticket_id(p), "age_min": round(age, 1)})
    for p in _ops_walk_md(qb / "진행중"):
        try:
            age = (now_ts - p.stat().st_mtime) / 60
        except OSError:
            continue
        if age > _OPS8_DOING_OLD_MIN:
            stale_d.append({"id": _ops_ticket_id(p), "age_min": round(age, 1)})
    stale_w.sort(key=lambda x: -x["age_min"])
    stale_d.sort(key=lambda x: -x["age_min"])
    i2 = {"wait_threshold_min": _OPS8_WAIT_OLD_MIN, "doing_threshold_min": _OPS8_DOING_OLD_MIN,
          "wait_count": len(stale_w), "doing_count": len(stale_d),
          "count": len(stale_w) + len(stale_d),
          "items": ([dict(x, stage="대기") for x in stale_w[:8]]
                    + [dict(x, stage="진행중") for x in stale_d[:8]])}

    # 3) 가짜 완료 비율(최근 24h): 엄격 rc==0·실물 영수증 누락 완료 시도
    # 261228 슬롯4(무증거완료 원인 규명): 종전에는 완료 시각이 머리말에 없는 옛 티켓을 파일 mtime
    #   으로 세어, 12-27 13:25 일괄 이동으로 mtime 이 갱신된 옛 완료 82건이 '최근 24h 무증거 완료'
    #   로 둔갑했다(실측 87건 중 82건). 또 verify_result 문자열만 보고 verify_cmd·verify_level 로
    #   검증한 완료 4건을 누락했다. → 창 판정은 completed_at|verified_at 만(mtime 폴백 없음),
    #   증거는 verify_result 통과 또는 verify_cmd+verify_level(≠0) 로 인정. 자동 채움 줄은 증거로
    #   세지 않는다. 롤백: FAKE_COMPLETION_V2=0 → 종전 계산 그대로.
    cut = now_ts - _OPS8_DONE_WINDOW_SEC
    _fc_v2 = os.environ.get("FAKE_COMPLETION_V2", "1").strip() != "0"
    done_recent = []
    fc_undated = 0
    for p in _ops_walk_md(qb / "완료", exclude_top=("_아카이브",)):
        try:
            mt = p.stat().st_mtime
        except OSError:
            continue
        if mt < cut - 3600:
            continue
        txt = _ops_read_head(p, 20000)
        if not txt:
            continue
        fm = _ops_fm(txt)
        if _fc_v2:
            ca = _ops_iso_to_ts(fm.get("completed_at")) or _ops_iso_to_ts(fm.get("verified_at"))
            if ca is None:
                fc_undated += 1  # 완료 시각 없는 옛/이동 티켓 — mtime 으로 24h 창에 넣지 않는다
                continue
        else:
            ca = _ops_iso_to_ts(fm.get("completed_at")) or mt
        if ca >= cut:
            done_recent.append((p, fm, txt))
    ev_n = 0
    fake = []
    for p, fm, txt in done_recent:
        vr = fm.get("verify_result") or ""
        evok = bool(re.search(r"(통과|pass|ok|success|true)", vr, re.I))
        has_how = ("확인 방법" in txt) and ("증거 자리" in txt)
        miss = str(fm.get("evidence_missing", "")).lower() in ("true", "yes", "예")
        if _fc_v2:
            # 〔자동 채움〕 줄은 도구가 채운 것이라 증거로 세지 않는다.
            real_how = any(
                ("확인 방법" in ln or "증거 자리" in ln) and "자동 채움" not in ln
                for ln in txt.splitlines()
            )
            vcmd = str(fm.get("verify_cmd") or "").strip()
            has_vcmd = bool(vcmd) and vcmd.lower() not in ("none", "없음", "-")
            vlvl = str(fm.get("verify_level") or "").strip()
            vcmd_ok = has_vcmd and vlvl != "0"
            ok = (not miss) and real_how and (evok or vcmd_ok)
        else:
            ok = bool(fm.get("completed_at")) and evok and has_how and not miss
        if ok:
            ev_n += 1
        else:
            fake.append(p.name[:48])
    tot = len(done_recent)
    i3 = {"window_hours": 24, "completed": tot, "evidenced": ev_n, "fake": len(fake),
          "fake_ratio": round(len(fake) / tot, 3) if tot else 0.0, "sample": fake[:5]}
    if _fc_v2:
        i3["metric"] = "v2: completed_at|verified_at 만(mtime 폴백 없음) · verify_cmd+verify_level 인정 · 자동채움 제외"
        i3["undated_ignored"] = fc_undated

    # 4) 한도·충전 시간: limit_waiting 워커 수 + 해제 예상 시각(없으면 UNKNOWN)
    ws_data = {}
    if wd.is_dir():
        for f in sorted(wd.glob("*.json")):
            try:
                ws_data[f.stem] = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
    limits = [{"worker": w, "reset_at": str(d.get("reset_at") or "UNKNOWN")}
              for w, d in ws_data.items() if str(d.get("status") or "") == "limit_waiting"]
    i4 = {"count": len(limits), "workers": limits}

    # 5) 빈손 담당자: working인데 티켓 없음 / idle인데 티켓 잠김
    empty = []
    for w, d in ws_data.items():
        st = str(d.get("status") or "").lower()
        tk = d.get("ticket")
        if st == "working" and not tk:
            empty.append({"worker": w, "status": st, "ticket": "", "why": "working_no_ticket"})
        elif st == "idle" and tk:
            empty.append({"worker": w, "status": st, "ticket": str(tk), "why": "idle_with_ticket"})
    i5 = {"count": len(empty), "items": empty}

    # 6) 중복 배정: 같은 티켓 id·요청 제목이 대기/진행중에 여러 파일
    ids: dict = {}
    titles: dict = {}
    for sub in (wait_dir, qb / "진행중"):
        for p in _ops_walk_md(sub):
            fm = _ops_fm(_ops_read_head(p, 2000))
            tid = (fm.get("id") or p.stem).strip()
            ids.setdefault(tid, []).append(p.name[:48])
            ti = re.sub(r"\s+", " ", fm.get("title", "")).strip().lower()
            if len(ti) > 12:
                titles.setdefault(ti, []).append(tid)
    dup_ids = {k: v for k, v in ids.items() if len(v) > 1}
    dup_titles = {k: v for k, v in titles.items() if len(v) > 1}
    i6 = {"count": len(dup_ids) + len(dup_titles),
          "id_groups": [{"id": k, "files": v[:4]} for k, v in list(dup_ids.items())[:8]],
          "title_groups": [{"title": k[:60], "ids": v[:4]} for k, v in list(dup_titles.items())[:8]]}

    # 7) 규칙 버전 일치: protected_core_hashes 기준선 vs 실제 파일 SHA-256
    rule = {"ok": True, "checked": 0, "ok_count": 0, "mismatches": []}
    try:
        ph = json.loads((HOME / ".hermes" / "protected_core_hashes.json").read_text(encoding="utf-8"))
        if isinstance(ph, dict):
            for path, want in ph.items():
                rule["checked"] += 1
                rp = pathlib.Path(path)
                if not rp.is_file():
                    rule["mismatches"].append({"file": path, "why": "missing"})
                    continue
                if hashlib.sha256(rp.read_bytes()).hexdigest() != str(want):
                    rule["mismatches"].append({"file": path, "why": "hash_mismatch"})
                else:
                    rule["ok_count"] += 1
    except Exception as e:  # noqa: BLE001
        rule = {"ok": False, "error": str(e)[:100]}
    if rule.get("mismatches"):
        rule["ok"] = False
    try:
        pb = json.loads((STATE / "policy_baseline.json").read_text(encoding="utf-8"))
        rule["policy_baseline_version"] = pb.get("version")
    except Exception:
        rule["policy_baseline_version"] = None
    i7 = rule

    # 8) 폰 눈확인 대기(최근 24h 최종완료 중 폰 증거 미확인)
    pe_wait = []
    for p, fm, txt in done_recent:
        is_final = fm.get("completion_stage") == "최종완료"
        pe = bool(re.search(r"phone_eye_check:\s*[\"']?\s*(true|yes|완료|통과)", txt)
                  or re.search(r"폰 ?눈확인[^\n]{0,30}(완료|통과|이상 ?없|정상|확인했)", txt))
        pm = bool(re.search(r"폰 ?눈확인[^\n]{0,30}(아직|미확인|안 ?됨|필요|대기)", txt))
        if (is_final and (not pe or pm)) or pm:
            pe_wait.append(p.name[:48])
    i8 = {"count": len(pe_wait), "items": pe_wait[:10]}

    return {
        "generated_at": _now_iso(),
        "deterministic": True,
        "llm_calls": 0,
        "indicators": {
            "1_approval_wait": i1,
            "2_stale_tickets": i2,
            "3_fake_completion_ratio": i3,
            "4_limit_waiting": i4,
            "5_empty_hands": i5,
            "6_duplicate_assignment": i6,
            "7_rule_version": i7,
            "8_phone_eye_wait": i8,
        },
    }


# ---------- 261228 EFFECT_SCORECARD_V1 ③: 하루 1장 효과 성적표 ----------
def _esc_iso_ts(v):
    try:
        return datetime.datetime.fromisoformat(str(v).strip()).timestamp()
    except Exception:  # noqa: BLE001
        return None


def _esc_done_counts(now_ts: float) -> dict:
    """queue.db 읽기 전용: events(kind=transition, detail '완료%')로 최근 24h·직전 24h 고유 완료 수."""
    res = {"done_24h": None, "done_prev_24h": None, "transitions_24h": None,
           "transitions_prev_24h": None, "db_ok": False}
    if not _ESC_DB.is_file():
        res["error"] = "queue.db 없음"
        return res
    try:
        import sqlite3
        con = sqlite3.connect("file:%s?mode=ro" % _ESC_DB, uri=True, timeout=2.0)
        try:
            cur = con.cursor()
            for tag, lo, hi in (("24h", now_ts - _ESC_WINDOW, now_ts),
                                ("prev_24h", now_ts - 2 * _ESC_WINDOW, now_ts - _ESC_WINDOW)):
                uniq, total = cur.execute(
                    "select count(distinct ticket_id), count(*) from events "
                    "where kind='transition' and ts >= ? and ts < ? and detail like '완료%'",
                    (lo, hi)).fetchone()
                res["done_" + tag] = int(uniq or 0)
                res["transitions_" + tag] = int(total or 0)
            res["db_ok"] = True
        finally:
            con.close()
    except Exception as e:  # noqa: BLE001
        res["error"] = str(e)[:120]
    return res


def _esc_load_avgs(now_ts: float) -> dict:
    """before_after_history.json 표본으로 최근 24h·직전 24h 평균 load1 (recent→hours→days 순)."""
    res = {"load1_avg_24h": None, "load1_avg_prev_24h": None,
           "load1_samples_24h": 0, "load1_samples_prev_24h": 0,
           "load1_source": None, "load1_by_day": {}}
    try:
        h = json.loads(_ESC_HISTORY.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        h = None
    if isinstance(h, dict):
        for key in ("recent", "hours"):
            items = h.get(key)
            pairs = []
            if key == "recent" and isinstance(items, list):
                pairs = [(_esc_iso_ts(x.get("t")), x.get("load1")) for x in items if isinstance(x, dict)]
            elif key == "hours" and isinstance(items, dict):
                pairs = [(_esc_iso_ts(v.get("ts")), v.get("load1")) for v in items.values() if isinstance(v, dict)]
            cur = [float(l) for t, l in pairs if t is not None and isinstance(l, (int, float))
                   and now_ts - _ESC_WINDOW <= t < now_ts]
            prv = [float(l) for t, l in pairs if t is not None and isinstance(l, (int, float))
                   and now_ts - 2 * _ESC_WINDOW <= t < now_ts - _ESC_WINDOW]
            if len(cur) >= 3 and len(prv) >= 3:
                res.update(load1_avg_24h=round(sum(cur) / len(cur), 2),
                           load1_avg_prev_24h=round(sum(prv) / len(prv), 2),
                           load1_samples_24h=len(cur), load1_samples_prev_24h=len(prv),
                           load1_source="before_after_history.json:%s(%d/%d표본)" % (key, len(cur), len(prv)))
                break
        days = h.get("days") if isinstance(h.get("days"), dict) else {}
        try:
            for k in sorted(days)[-3:]:
                v = (days.get(k) or {}).get("load1")
                if isinstance(v, (int, float)):
                    res["load1_by_day"][k] = round(float(v), 2)
        except Exception:  # noqa: BLE001
            pass
        if res["load1_avg_24h"] is None and len(res["load1_by_day"]) >= 2:
            ks = sorted(res["load1_by_day"])
            res.update(load1_avg_24h=res["load1_by_day"][ks[-1]],
                       load1_avg_prev_24h=res["load1_by_day"][ks[-2]],
                       load1_source="before_after_history.json:days(일별 대표값)")
    return res


def _esc_health() -> dict:
    try:
        h = json.loads(_ESC_HEALTH.read_text(encoding="utf-8"))
        obs = h.get("observed") if isinstance(h.get("observed"), dict) else {}
        return {"day": h.get("day"), "generated_at": h.get("generated_at"),
                "load5": obs.get("load5"), "sustained_high": obs.get("sustained_high")}
    except Exception:  # noqa: BLE001
        return {}


def _esc_brief_load1():
    try:
        for ln in _ESC_BRIEF.read_text(encoding="utf-8", errors="replace").splitlines()[:40]:
            m = re.search(r"부하\(load1\):\s*([0-9.]+)", ln)
            if m:
                return float(m.group(1))
    except Exception:  # noqa: BLE001
        pass
    return None


def _esc_loads_now():
    """now 시각 load 측정값 — 측정 전용 정본 load_gate.raw_loads()(load1, load5, load15) 경유.

    261228 L2 수리: 직접 load1 조회는 R1(legacy_relic_guard)·FW-004·DYN-001 적중이므로
    load_gate 정본만 쓴다. 실패하면 None(호출부에서 load1_now=None 처리).
    """
    try:
        import load_gate as _lg_esc
    except Exception:  # noqa: BLE001
        try:
            _sd = str(pathlib.Path(__file__).resolve().parent)
            if _sd not in sys.path:
                sys.path.insert(0, _sd)
            import load_gate as _lg_esc
        except Exception:  # noqa: BLE001
            return None
    try:
        return _lg_esc.raw_loads()
    except Exception:  # noqa: BLE001
        return None


def build_throughput_delta(now: float | None = None, psi_data: dict | None = None) -> dict:
    """하루 1장 효과 성적표: 최근 24h vs 직전 24h 완료 건수·시간당 완료·load1(+현재 PSI)."""
    now_ts = time.time() if now is None else float(now)
    done = _esc_done_counts(now_ts)
    load = _esc_load_avgs(now_ts)
    _raw_loads_now = _esc_loads_now()
    try:
        load1_now = round(float(_raw_loads_now[0]), 2)
    except (TypeError, IndexError, ValueError):
        load1_now = None
    psi = psi_data.get("psi_some_avg10") if isinstance(psi_data, dict) else None
    psi = psi if isinstance(psi, dict) else {}

    def _pct(a, b):
        try:
            if a is None or b in (None, 0):
                return None
            return round((float(a) - float(b)) * 100.0 / float(b), 1)
        except Exception:  # noqa: BLE001
            return None

    d24, dprev = done.get("done_24h"), done.get("done_prev_24h")
    # 261229-P2B VALID_DONE_CANON_V1: 24h·직전24h 완료 수를 정본 4칸 함수에서 읽는다(=0 이면 예전 그대로)
    canon_cur = _valid_done_canon(now_ts)
    canon_prev = _valid_done_canon(now_ts - _ESC_WINDOW) if canon_cur else None
    if canon_cur:
        d24 = canon_cur.get("total_24h")
        if canon_prev:
            dprev = canon_prev.get("total_24h")
    per_h = round(d24 / 24.0, 2) if isinstance(d24, int) else None
    per_h_prev = round(dprev / 24.0, 2) if isinstance(dprev, int) else None
    done_pct = _pct(d24, dprev)
    load_pct = _pct(load.get("load1_avg_24h"), load.get("load1_avg_prev_24h"))

    verdict = "판단불가"
    if done_pct is not None and load_pct is not None:
        if abs(done_pct) < 5.0 and abs(load_pct) < 5.0:
            verdict = "비슷"
        elif done_pct > 0 and load_pct <= 0:
            verdict = "개선"
        elif done_pct < 0 and load_pct > 0:
            verdict = "악화"
        else:
            verdict = "혼합"

    parts = []
    if isinstance(d24, int):
        s = "24h 완료 %d건(%.2f/h)" % (d24, per_h)
        if done_pct is not None:
            s += " · 직전24h %d건 대비 %+.1f%%" % (dprev, done_pct)
        parts.append(s)
    if load.get("load1_avg_24h") is not None:
        s = "평균 load1 %s" % load["load1_avg_24h"]
        if load_pct is not None:
            s += " (직전 %s, %+.1f%%) " % (load["load1_avg_prev_24h"], load_pct)
        parts.append(s.strip())
    if load1_now is not None:
        parts.append("지금 load1 %s" % load1_now)
    if psi.get("cpu") is not None:
        parts.append("CPU PSI %s%%" % psi.get("cpu"))
    parts.append("판정 %s" % verdict)

    out = {
        "version": "EFFECT_SCORECARD_V1",
        "generated_at": _now_iso(),
        "window_hours": 24,
        "done_24h": d24,
        "done_prev_24h": dprev,
        "done_buckets": (canon_cur.get("buckets") if canon_cur else None),
        "done_delta_pct": done_pct,
        "per_hour_24h": per_h,
        "per_hour_prev_24h": per_h_prev,
        "transitions_24h": done.get("transitions_24h"),
        "transitions_prev_24h": done.get("transitions_prev_24h"),
        "db_ok": done.get("db_ok"),
        "load1_now": load1_now,
        "load1_avg_24h": load.get("load1_avg_24h"),
        "load1_avg_prev_24h": load.get("load1_avg_prev_24h"),
        "load1_delta_pct": load_pct,
        "load1_samples_24h": load.get("load1_samples_24h"),
        "load1_samples_prev_24h": load.get("load1_samples_prev_24h"),
        "load1_source": load.get("load1_source"),
        "load1_by_day": load.get("load1_by_day"),
        "psi_some_avg10_now": {k: psi.get(k) for k in ("cpu", "memory", "io")},
        "daily_health": _esc_health(),
        "brief_load1": _esc_brief_load1(),
        "verdict": verdict,
        "summary": " · ".join(parts),
        "method": (("완료=정본 4칸(factory_five_lights.canonical_done_4buckets · 완료 폴더 머리말 completed_at 24h, mtime 미사용) · "
                    if canon_cur else
                    "완료=queue.db events(kind=transition, detail '완료%') 고유 ticket_id · ") +
                   "load1 평균=before_after_history.json 표본(recent→hours→days) · PSI=현재값만(이력 없음) · 읽기 전용 · LLM 0"),
    }
    if done.get("error"):
        out["db_error"] = done["error"]
    return out


# ---------- 261228 CODEX_FREE_7D_TRACK_V1 (#120): 코덱스 없이 7일 자립 합격표 ----------
def _cf7_worker_family(name) -> str:
    w = str(name or "").strip().lower()
    if not w:
        return ""
    if w.startswith(_CF7_FREE_PREFIXES):
        return "free"
    if w.startswith("codex"):
        return "codex"
    if w.startswith("gemini"):
        return "gemini"
    if w.startswith("pickle"):
        return "pickle"
    return "other"


def _cf7_iso_ts(v):
    try:
        return datetime.datetime.fromisoformat(str(v).strip()).timestamp()
    except Exception:  # noqa: BLE001
        return None


def _cf7_read_frontmatter(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            head = fh.read(4000)
    except OSError:
        return {}
    m = re.match(r"^\ufeff?---\r?\n(.*?)\r?\n---", head, re.S)
    out: dict = {}
    if not m:
        return out
    for ln in m.group(1).splitlines():
        if ":" in ln and ln[:1] not in (" ", "\t", "-"):
            k, v = ln.split(":", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _cf7_count_completed(day_start: float, day_end: float, done_root=None) -> dict:
    """그 날(completed_at) 완료된 티켓을 완료자(completed_by→claimed_by)로 나눠 센다. 읽기 전용."""
    res = {"free": 0, "codex": 0, "gemini": 0, "pickle": 0, "other": 0, "by_worker": {}, "files": 0}
    root_dir = _CF7_DONE_ROOT if done_root is None else pathlib.Path(done_root)
    if not root_dir.is_dir():
        return res
    for root, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if "아카이브" not in d and d.lower() not in ("_archive", "archive")]
        for fn in files:
            if not fn.endswith(".md"):
                continue
            p = os.path.join(root, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            if st.st_mtime < day_start - 120:   # 그 날 전에 마지막으로 쓰인 파일은 그 날 완료가 아니다(값싼 1차 거르기)
                continue
            fm = _cf7_read_frontmatter(p)
            ts = _cf7_iso_ts(fm.get("completed_at") or "")
            if ts is None:
                ts = st.st_mtime
            if not (day_start <= ts < day_end):
                continue
            who = str(fm.get("completed_by") or fm.get("claimed_by") or "").strip()
            fam = _cf7_worker_family(who) or "other"
            res["files"] += 1
            res[fam] = res.get(fam, 0) + 1
            if fam == "free":
                key = who.split("_")[0]
                res["by_worker"][key] = res["by_worker"].get(key, 0) + 1
    return res


def _cf7_count_runs(day_start: float, day_end: float, runs_dir=None) -> dict:
    """그 날 무료 일꾼(muse*/keyring*/hermes*)의 work_core 실행 결과 — 완료 후보·실패(FAIL)·보류."""
    res = {"free_runs": 0, "free_done": 0, "free_fail": 0, "free_hold": 0, "fail_tickets": []}
    d = _CF7_RUNS if runs_dir is None else pathlib.Path(runs_dir)
    if not d.is_dir():
        return res
    try:
        names = os.listdir(d)
    except OSError:
        return res
    for fn in names:
        if not fn.endswith(".json"):
            continue
        p = d / fn
        try:
            st = p.stat()
        except OSError:
            continue
        if not (day_start <= st.st_mtime < day_end):
            continue
        try:
            j = json.loads(p.read_text(encoding="utf-8", errors="replace"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(j, dict):
            continue
        w = str(j.get("worker") or "")
        if not w:
            m = re.match(r"(?:lease_token:)?([^:@]+)", str(j.get("lease_token") or ""))
            w = m.group(1) if m else ""
        if _cf7_worker_family(w) != "free":
            continue
        res["free_runs"] += 1
        oc = str(j.get("outcome") or "").upper()
        if oc == "CANDIDATE_DONE":
            res["free_done"] += 1
        elif oc == "HOLD":
            res["free_hold"] += 1
        elif oc == "FAIL":
            res["free_fail"] += 1
            if len(res["fail_tickets"]) < 5:
                res["fail_tickets"].append(str(j.get("ticket") or fn)[:40])
    return res


def _cf7_load_scorecard() -> dict:
    try:
        d = json.loads(_CF7_SCORECARD.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("days"), dict):
            return d
    except Exception:  # noqa: BLE001
        pass
    return {"version": "CODEX_FREE_7D_TRACK_V1", "days": {}}


def _cf7_dday(day: datetime.date) -> int:
    return (_CF7_DEADLINE - day).days


def _cf7_streak(days: dict, today: datetime.date) -> tuple:
    """오늘(아직 합격 전이면 어제)부터 거꾸로 이어진 합격 일수와 그 시작일."""
    d = today
    row = days.get(d.isoformat())
    if not (isinstance(row, dict) and row.get("pass")):
        d = d - datetime.timedelta(days=1)
    streak, start = 0, None
    for _ in range(400):
        row = days.get(d.isoformat())
        if not (isinstance(row, dict) and row.get("pass")):
            break
        streak += 1
        start = d.isoformat()
        d = d - datetime.timedelta(days=1)
    return streak, start


def build_codex_free_7d(now_ts: float | None = None, dry_run: bool = False) -> dict:
    """#120 코덱스 없이 7일 자립 합격표 — 오늘 칸 갱신(원자 저장) + 1줄 요약."""
    now_ts = time.time() if now_ts is None else float(now_ts)
    today = datetime.datetime.fromtimestamp(now_ts).astimezone().date()
    day_start = datetime.datetime(today.year, today.month, today.day).astimezone().timestamp()
    day_end = day_start + 86400.0
    done = _cf7_count_completed(day_start, day_end)
    runs = _cf7_count_runs(day_start, day_end)
    free_done = int(done.get("free") or 0)
    free_fail = int(runs.get("free_fail") or 0)
    zero_fail = free_fail == 0
    passed = bool(free_done >= 1 and zero_fail)

    card = _cf7_load_scorecard()
    days = card.get("days") if isinstance(card.get("days"), dict) else {}
    row = {
        "date": today.isoformat(),
        "free_done": free_done,
        "free_fail": free_fail,
        "free_hold": int(runs.get("free_hold") or 0),
        "free_runs": int(runs.get("free_runs") or 0),
        "fail_tickets": runs.get("fail_tickets") or [],
        "by_worker": done.get("by_worker") or {},
        "zero_fail": zero_fail,
        "pass": passed,
        "d_day": _cf7_dday(today),
        "updated_at": _now_iso(),
    }
    days[today.isoformat()] = row
    for k in sorted(days):   # 오래된 칸은 60일만 남긴다
        if k < (today - datetime.timedelta(days=_CF7_KEEP_DAYS)).isoformat():
            days.pop(k, None)
    streak, start = _cf7_streak(days, today)
    passed_days = sum(1 for r in days.values() if isinstance(r, dict) and r.get("pass"))
    first_day = min(days) if days else today.isoformat()
    d_day = _cf7_dday(today)
    line = (
        "D%s%d · %s 무료완료 %d건 · 실패 %d건 %s · 연속 %d/%d일 · 실측 시작 %s"
        % ("-" if d_day >= 0 else "+", abs(d_day), today.strftime("%m-%d"), free_done, free_fail,
           "✅ 0건" if zero_fail else "❌", streak, _CF7_GOAL_DAYS, first_day)
    )
    out = {
        "version": "CODEX_FREE_7D_TRACK_V1",
        "generated_at": _now_iso(),
        "today": today.isoformat(),
        "deadline": _CF7_DEADLINE.isoformat(),
        "d_day": d_day,
        "goal_days": _CF7_GOAL_DAYS,
        "free_workers": ["muse", "keyring", "hermes"],
        "day": row,
        "streak_days": streak,
        "streak_start": start,
        "first_day": first_day,
        "pass_7d": bool(streak >= _CF7_GOAL_DAYS),
        "passed_days_total": passed_days,
        "scored_days": len(days),
        "line": line,
        "method": "완료=완료/ 티켓 머리말 completed_at(없으면 mtime)·completed_by(없으면 claimed_by)가 muse*/keyring*/hermes* 인 건 · "
                  "실패=state/work_core_runs/*.json(그날 mtime·무료 일꾼·outcome=FAIL) · 합격=완료>=1 그리고 실패 0건 · "
                  "마감=2027-01-26(Codex 만료) · 읽기 전용 · LLM 0",
    }
    if not dry_run:
        card.update({
            "version": "CODEX_FREE_7D_TRACK_V1",
            "updated_at": _now_iso(),
            "deadline": _CF7_DEADLINE.isoformat(),
            "goal_days": _CF7_GOAL_DAYS,
            "free_workers": ["muse", "keyring", "hermes"],
            "days": days,
        })
        try:
            _write_out(_CF7_SCORECARD, json.dumps(card, ensure_ascii=False, indent=2))
        except Exception as e:  # noqa: BLE001
            out["save_error"] = str(e)[:120]
    return out


_CLI_FLAG_WITH_ARG = re.compile(r"^--(type|kind|from|ticket|scope)\s+\S+\s+")
_CLI_FLAG_MESSAGE = re.compile(r"^--(message|pin)\s+")


def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _read_token() -> str:
    tok = os.environ.get("PICKLE_BRIDGE_TOKEN", "")
    if tok:
        return tok
    for ep in (HOME / ".hermes/.env", HOME / "pickle_bridge.env", HOME / ".env"):
        if ep.is_file():
            for ln in ep.read_text(encoding="utf-8", errors="replace").splitlines():
                if "BRIDGE_TOKEN" in ln and "=" in ln:
                    tok = ln.split("=", 1)[1].strip().strip('"').strip("'")
                    break
        if tok:
            break
    return tok


def _diag(tok: str, act: str) -> dict:
    try:
        req = urllib.request.Request(
            DIAG_URL + act, headers={"Authorization": f"Bearer {tok}"}
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:120]}


def _parse_frontmatter(text: str) -> dict:
    """'---' 사이의 단순 key: value 프론트매터만 읽는다 (YAML 의존 없음)."""
    m = re.match(r"^\ufeff?---\r?\n(.*?)\r?\n---", text, re.S)
    fm = {}
    if not m:
        return fm
    for ln in m.group(1).splitlines():
        if ":" not in ln or ln[:1] in (" ", "\t", "-"):
            continue
        k, v = ln.split(":", 1)
        fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm


def build_in_progress(qbase: pathlib.Path | None = None, limit: int = 40) -> list[dict]:
    """진행중/<담당폴더>/*.md 를 읽어 티켓 id·담당자·단계를 목록으로 돌려준다."""
    d = (qbase or QBASE) / "진행중"
    items: list[dict] = []
    if not d.is_dir():
        return items
    try:
        files = sorted(d.rglob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return items
    for p in files:
        if ".bak" in p.name:
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:2500]
        except OSError:
            continue
        fm = _parse_frontmatter(head)
        folder = p.parent.name if p.parent != d else ""
        assignee = fm.get("claimed_by") or folder or fm.get("assignee") or fm.get("owner") or ""
        try:
            mtime = datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%m-%d %H:%M")
        except OSError:
            mtime = ""
        items.append({
            "id": fm.get("id") or p.stem,
            "title": fm.get("title") or "",
            "owner": fm.get("owner") or "",
            "assignee": assignee,
            "claimed_by": fm.get("claimed_by") or folder or "",
            "stage": fm.get("stage") or "",
            "claimed_at": fm.get("claimed_at") or "",
            "target_file": fm.get("target_file") or "",
            "priority": str(fm.get("priority") or ""),
            "mtime": mtime,
        })
        if len(items) >= limit:
            break
    return items


def _redis(*args: str, timeout: float = 3.0) -> str:
    try:
        r = subprocess.run(
            ["redis-cli", "--raw", *args], capture_output=True, text=True, timeout=timeout
        )
        return r.stdout or ""
    except Exception:  # noqa: BLE001
        return ""


def _load_team_log_index(max_items: int = 500) -> dict:
    """team:log(redis) 최근 메시지에서 id -> {from, to, summary} 색인."""
    idx: dict = {}
    raw = _redis("LRANGE", "team:log", "0", str(max_items - 1))
    for ln in (raw or "").splitlines():
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        try:
            jd = json.loads(ln)
        except Exception:  # noqa: BLE001
            continue
        mid = str(jd.get("id") or "")
        if mid:
            idx[mid] = jd
    return idx


def _load_notice_senders() -> dict:
    """team_notices.json 에서 notice_id(와 숫자 접미사) -> from."""
    m: dict = {}
    if not NOTICES.is_file():
        return m
    try:
        d = json.loads(NOTICES.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return m
    if isinstance(d, dict):
        for k, v in d.items():
            if not isinstance(v, dict):
                continue
            frm = v.get("from") or ""
            nid = str(v.get("notice_id") or k)
            if not (nid and frm):
                continue
            m[nid] = frm
            if "_" in nid:
                m.setdefault("suffix:" + nid.split("_", 1)[1], frm)
    return m


def _clean_summary(s) -> str:
    """team_bus CLI 인자 껍데기('--type info --message ')를 벗긴다."""
    s = str(s or "").strip()
    for _ in range(4):
        m = _CLI_FLAG_WITH_ARG.match(s)
        if m:
            s = s[m.end():].strip()
            continue
        m = _CLI_FLAG_MESSAGE.match(s)
        if m:
            s = s[m.end():].strip()
            continue
        break
    return s


def _bracket_sender(summary: str) -> str:
    """옛 줄이 앞머리에 '[keyring_4]' 처럼 ASCII 이름을 달고 있으면 그 이름."""
    s = str(summary or "")
    if s.startswith("[") and "]" in s[:40]:
        p = s[1:s.find("]")]
        if p and all(ord(ch) < 128 and (ch.isalnum() or ch in "_-") for ch in p):
            return p
    return ""


def normalize_bus_item(jd: dict, log_index: dict | None = None,
                       notice_senders: dict | None = None, ask_lookup=None) -> dict:
    """team_bus_hub.jsonl 한 줄(실제 스키마: summary/topic 중심)을 from/to/msg/at 로 맞춘다."""
    log_index = log_index or {}
    notice_senders = notice_senders or {}
    mid = str(jd.get("id") or "")
    frm = str(jd.get("from") or jd.get("by") or jd.get("sender") or "").strip()
    if not frm and mid:
        lg = log_index.get(mid) or {}
        frm = str(lg.get("from") or "").strip()
    if not frm and mid:
        frm = notice_senders.get(mid) or ""
        if not frm and "_" in mid:
            frm = notice_senders.get("suffix:" + mid.split("_", 1)[1]) or ""
    if not frm and mid and ask_lookup is not None:
        try:
            frm = str(ask_lookup(mid) or "").strip()
        except Exception:  # noqa: BLE001
            frm = ""
    if not frm:
        frm = _bracket_sender(str(jd.get("summary") or ""))
    to = jd.get("to") or jd.get("target") or jd.get("ch") or jd.get("topic") or ""
    if isinstance(to, (list, tuple)):
        to = ",".join(str(x) for x in to)[:120]
    to = str(to).strip() or MISSING_FROM
    msg = _clean_summary(
        jd.get("msg") or jd.get("text") or jd.get("body") or jd.get("summary") or ""
    )
    return {
        "from": frm or MISSING_FROM,
        "to": to,
        "msg": msg[:140],
        "at": str(jd.get("ts") or jd.get("at") or ""),
    }


def build_recent_team_bus(limit: int = 15) -> list[dict]:
    if not HUB_JSONL.is_file():
        return []
    lines = HUB_JSONL.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
    parsed = []
    for ln in lines:
        if not ln.strip():
            continue
        try:
            parsed.append(json.loads(ln))
        except Exception:  # noqa: BLE001
            continue
    parsed.reverse()
    need_lookup = any(
        not (jd.get("from") or jd.get("by") or jd.get("sender")) for jd in parsed
    )
    log_index = _load_team_log_index() if need_lookup else {}
    notice_senders = _load_notice_senders() if need_lookup else {}
    ask_cache: dict = {}

    def _ask_lookup(qid: str) -> str:
        if not str(qid).startswith("q_"):
            return ""
        if qid not in ask_cache:
            ask_cache[qid] = _redis("HGET", "team:ask:" + qid, "from").strip()
        return ask_cache[qid]

    return [
        normalize_bus_item(jd, log_index=log_index, notice_senders=notice_senders, ask_lookup=_ask_lookup)
        for jd in parsed
    ]


def _canonical_queue_counts():
    """[261229 STRUCT5YR-1] DIAG_QCOUNT_CANON_V1(기본 1 · =0 롤백): 큐 4칸 정본 = queue_ssot_view.canonical_queue_view().counts.
    상황판 queue_counts 가 read_counts 와 같은 숫자(사본 1장·아카이브 제외 규칙)를 쓰게 한다. 실패·결측이면 None(옛 경로)."""
    if os.environ.get("DIAG_QCOUNT_CANON_V1", "1").strip() == "0":
        return None
    try:
        _zr = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zr_modules")
        if _zr not in sys.path:
            sys.path.insert(0, _zr)
        import queue_ssot_view as _qsv
        _cv = _qsv.canonical_queue_view(with_valid_done=False)   # counts 만(유효완료는 _valid_done_canon 따로 1회)
        if not isinstance(_cv, dict) or _cv.get("error") or _cv.get("missing"):
            return None   # 결측·오류 결과는 정본으로 쓰지 않는다 → 옛 diag/로컬 폴백
        _c = (_cv or {}).get("counts") if isinstance(_cv, dict) else None
        if not isinstance(_c, dict):
            return None
        out = {}
        for _k in ("대기", "진행중", "보류", "완료"):
            _v = _c.get(_k)
            if not isinstance(_v, int) or isinstance(_v, bool):
                return None
            out[_k] = _v
        return out
    except Exception:  # noqa: BLE001
        return None


def _local_queue_counts(qbase: pathlib.Path | None = None) -> dict:
    """[261229 슬롯2] 큐 폴더 로컬 직접 집계(diag_readonly_ttl.queue_counts 와 같은 규칙: *.md, ".bak" 제외, 하위폴더 포함).
    [261229 STRUCT5YR-1] DIAG_QCOUNT_CANON_V1=1 이면 정본 canonical_queue_view counts 를 먼저 돌려준다(=0 롤백).
    /diag/readonly TTL 만료(403)로 queue_counts 를 못 받아도 같은 호스트의 큐 폴더를 읽어 채운다(읽기 전용·LLM 0)."""
    if qbase is None:
        _cc = _canonical_queue_counts()
        if _cc is not None:
            return _cc
    qb = qbase or QBASE
    data: dict = {}
    for folder in ("대기", "진행중", "보류", "완료"):
        d = qb / folder
        n = 0
        if d.is_dir():
            for _root, _dirs, _files in os.walk(d):
                n += sum(1 for _f in _files if _f.endswith(".md") and ".bak" not in _f)
        data[folder] = n
    return data


def build_wait_ready_split(qbase: pathlib.Path | None = None) -> dict:
    """[261229 슬롯2] 대기/ 를 '실행 대기(ready:true)'와 '승인·조건 대기(ready:false)'로 분리 집계한다.
    [261229 STRUCT5YR-1] WAIT_SPLIT_CANON_V1(기본 1 · =0 롤백): 정본 대기(맨위 *.md = queue_ssot_view.list_files)만
    총계·분할에 넣고, 하위 _아카이브는 '제외' 표기(archived_count · archived_excluded)로만 남긴다.
    → queue_counts['대기'] 정본값과 분할 합(runnable + blocked)이 정확히 같다.
    롤백: WAIT_READY_SPLIT_V1=0 → 이 필드를 만들지 않는다(옛 스냅샷 구조 그대로)."""
    qb = qbase or QBASE
    wait_dir = qb / "대기"
    runnable: list = []
    blocked: list = []
    archived: list = []
    paths = None
    if os.environ.get("WAIT_SPLIT_CANON_V1", "1").strip() != "0":
        try:
            _zr = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zr_modules")
            if _zr not in sys.path:
                sys.path.insert(0, _zr)
            import queue_ssot_view as _qsv
            paths = [pathlib.Path(x) for x in _qsv.list_files("대기", qb)]
        except Exception:  # noqa: BLE001
            paths = None
    if paths is not None:                      # 정본: 맨위 대기만 센다 · 하위 _아카이브는 제외로만 기록
        for p in sorted(paths):
            fm = _ops_fm(_ops_read_head(p, 4000))
            rv = str(fm.get("ready", "")).strip().strip('"').strip("'").lower()
            row = {"id": fm.get("id") or p.stem, "name": p.name, "ready": rv,
                   "archived": False, "blocked_reason": str(fm.get("blocked_reason", ""))[:120]}
            if rv == "false":
                blocked.append(row)
            else:
                runnable.append(row)
        if wait_dir.is_dir():
            for _root, _dirs, _files in os.walk(wait_dir):
                _rp = pathlib.Path(_root)
                if _rp == wait_dir:
                    continue
                for _f in _files:
                    if not (_f.endswith(".md") and ".bak" not in _f):
                        continue
                    _p = _rp / _f
                    _rel = _p.relative_to(wait_dir)
                    if not any(part.startswith("_") for part in _rel.parts[:-1]):
                        continue               # 정본 대기 = 맨위만 (하위 비아카이브 폴더도 제외)
                    _fm2 = _ops_fm(_ops_read_head(_p, 4000))
                    archived.append({"id": _fm2.get("id") or _p.stem, "name": str(_rel),
                                     "ready": str(_fm2.get("ready", "")).strip().strip('"').strip("'").lower(),
                                     "archived": True,
                                     "blocked_reason": str(_fm2.get("blocked_reason", ""))[:120]})
        return {"ok": True, "source": "queue_dir_대기", "total": len(runnable) + len(blocked),
                "ready_true_count": len(runnable), "ready_false_count": len(blocked),
                "approval_or_condition_wait_count": len(blocked), "runnable_count": len(runnable),
                "archived_count": len(archived), "archived_excluded": True,
                "runnable": runnable, "blocked": blocked, "archived": archived}
    # 옛 경로(WAIT_SPLIT_CANON_V1=0 롤백 또는 실패 폴백): 대기 전체 walk(아카이브 포함)
    paths = []
    if wait_dir.is_dir():
        for _root, _dirs, _files in os.walk(wait_dir):
            paths.extend(pathlib.Path(_root) / _f for _f in _files
                         if _f.endswith(".md") and ".bak" not in _f)
    for p in sorted(paths):
        rel = p.relative_to(wait_dir)
        is_arch = any(part.startswith("_") for part in rel.parts[:-1])
        fm = _ops_fm(_ops_read_head(p, 4000))
        rv = str(fm.get("ready", "")).strip().strip('"').strip("'").lower()
        row = {"id": fm.get("id") or p.stem, "name": str(rel) if is_arch else p.name, "ready": rv,
               "archived": is_arch, "blocked_reason": str(fm.get("blocked_reason", ""))[:120]}
        if rv == "false":
            blocked.append(row)
        elif is_arch:
            archived.append(row)
        else:
            runnable.append(row)
    return {"ok": True, "source": "queue_dir_대기", "total": len(runnable) + len(blocked) + len(archived),
            "ready_true_count": len(runnable) + len(archived), "ready_false_count": len(blocked),
            "approval_or_condition_wait_count": len(blocked), "runnable_count": len(runnable),
            "archived_count": len(archived), "runnable": runnable, "blocked": blocked, "archived": archived}


def _acquire_queue_counts(tok: str, current: dict | None = None) -> dict:
    """[261229 슬롯2] /diag/readonly queue_counts 우선 → 실패·결손 시 같은 호스트 큐 폴더를 직접 센다.
    [261229 STRUCT5YR-1] DIAG_QCOUNT_CANON_V1(기본 1 · =0 롤백): 맨 먼저 단일 정본 canonical_queue_view counts 를 쓰고,
    실패할 때만 기존 diag → 로컬 폴백으로 내려간다.
    QUEUE_COUNTS_LOCAL_FALLBACK_V1=0 → 로컬 폴백 없이 diag 결과 그대로(옛 동작 롤백)."""
    _cc = _canonical_queue_counts()
    if _cc is not None:
        return {"ok": True, "action": "queue_counts", "source": "canonical", "data": _cc}
    cur = current if isinstance(current, dict) else _diag(tok, "queue_counts")
    if os.environ.get("QUEUE_COUNTS_LOCAL_FALLBACK_V1", "1").strip() != "0":
        cd = cur.get("data") if isinstance(cur.get("data"), dict) else {}
        need = (cur.get("ok") is not True) or any(
            (not isinstance(cd.get(_k), int) or isinstance(cd.get(_k), bool))
            for _k in ("대기", "진행중", "보류", "완료"))
        if need:
            try:
                loc = _local_queue_counts()
                return {"ok": True, "action": "queue_counts", "source": "local_fallback",
                        "diag_error": str(cur.get("error") or "")[:120], "data": loc}
            except Exception as e:  # noqa: BLE001
                return dict(cur, local_fallback_error=str(e)[:80])
    return cur


def _refresh_volatile_counts(out: dict, tok: str) -> None:
    """[261229 슬롯2] CONSISTENCY_RETIME_V1(기본 1, 롤백 =0): 쓰기 직전 queue_counts·in_progress·
    wait_ready_split 를 한 번 더 맞춰, 스냅샷 계산 중 다른 일꾼의 선점·완료로 생기는
    '대기:snap!=folder' 레이스 불일치를 막는다."""
    if os.environ.get("CONSISTENCY_RETIME_V1", "1").strip() == "0":
        return
    try:
        _qc_cur = out.get("queue_counts") if isinstance(out.get("queue_counts"), dict) else {}
        if _qc_cur.get("source") == "local_fallback":
            out["queue_counts"] = _acquire_queue_counts(tok, {"ok": False, "error": "refresh"})
        else:
            out["queue_counts"] = _acquire_queue_counts(tok, _diag(tok, "queue_counts"))
        out["in_progress"] = build_in_progress()
        out["in_progress_count"] = len(out["in_progress"])
        if os.environ.get("WAIT_READY_SPLIT_V1", "1").strip() != "0":
            out["wait_ready_split"] = build_wait_ready_split()
    except Exception:  # noqa: BLE001
        pass


# ---------- 261230 TIMELINE_NOW_V1: 시간축(now·PAST·FUTURE·sync) + 공간축(affected) + 인과축 자리(cause_status·evidence_ref) ----------
# 기존 스냅샷 1장(N100_진단스냅샷.json)에 timeline 섹션 1개만 추가한다. 새 DB·데몬·문서 0.
# 롤백: TIMELINE_NOW_V1=0 → timeline 섹션을 만들지 않는다(옛 출력 그대로).
_TL_NAS_SNAP = pathlib.Path("/mnt/nas_10tb/hermes/05_야간백업/state/N100_진단스냅샷.json")
_TL_INV_STATE = HOME / "invest" / "state.json"
_TL_DASH = HOME / ".hermes" / "services" / "runtime" / "dashboard"
_TL_MESH = STATE / "dependency_mesh.json"
_TL_KST = datetime.timezone(datetime.timedelta(hours=9))
_TL_MESH_CACHE: dict = {}
_TL_RE_RESUME = re.compile(r"재개시각\s*대기\s*[:：]\s*([^\n;]+)")
_TL_RE_DT = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?")


def _tl_on() -> bool:
    return os.environ.get("TIMELINE_NOW_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _tl_kst_iso(ts=None) -> str:
    dt = datetime.datetime.fromtimestamp(time.time() if ts is None else float(ts), _TL_KST)
    return dt.replace(microsecond=0).isoformat()


def _tl_read_prev() -> dict:
    """덮어쓰기 직전의 기존 스냅샷(OUT_JSON)을 직전값으로 읽는다 — 별도 DB 0."""
    try:
        d = json.loads(OUT_JSON.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception as e:  # noqa: BLE001
        return {"_read_error": str(e)[:80]}


def _tl_summary(snap) -> dict:
    """직전·현재 스냅샷에서 비교할 핵심 요약값만 뽑는다(새 저장 없음·스냅샷이 곧 직전값)."""
    s = snap if isinstance(snap, dict) else {}
    qc = ((s.get("queue_counts") or {}).get("data") or {}) if isinstance(s.get("queue_counts"), dict) else {}
    wr = s.get("wait_ready_split") if isinstance(s.get("wait_ready_split"), dict) else {}
    vd = s.get("valid_done_canon") if isinstance(s.get("valid_done_canon"), dict) else {}
    ops = ((s.get("ops_8_indicators") or {}).get("indicators") or {}) if isinstance(s.get("ops_8_indicators"), dict) else {}
    slo = ((s.get("user_slo_3") or {}).get("apps") or {}) if isinstance(s.get("user_slo_3"), dict) else {}
    return {
        "대기": qc.get("대기"), "진행중": qc.get("진행중"), "보류": qc.get("보류"), "완료": qc.get("완료"),
        "진행중_건수": s.get("in_progress_count"),
        "대기_실행가능": wr.get("runnable_count"), "대기_조건대기": wr.get("ready_false_count"),
        "유효완료_24h": vd.get("valid_done"),
        "승인대기_건수": (ops.get("1_approval_wait") or {}).get("approval_tickets") if isinstance(ops, dict) else None,
        "정체티켓_건수": (ops.get("2_stale_tickets") or {}).get("count") if isinstance(ops, dict) else None,
        "공부_상태": (slo.get("study_save") or {}).get("status") if isinstance(slo, dict) else None,
        "음악_상태": (slo.get("music_play") or {}).get("status") if isinstance(slo, dict) else None,
        "투자시세_상태": (slo.get("invest_quote_fresh") or {}).get("status") if isinstance(slo, dict) else None,
    }


_TL_ORDER = ("대기", "진행중", "보류", "완료", "유효완료_24h", "승인대기_건수", "정체티켓_건수",
             "공부_상태", "음악_상태", "투자시세_상태")
_TL_ANCHOR = {
    "대기": "queue_board.py", "진행중": "queue_board.py", "보류": "queue_board.py", "완료": "work_core.py",
    "진행중_건수": "work_core.py", "대기_실행가능": "queue_board.py", "대기_조건대기": "queue_board.py",
    "유효완료_24h": "work_core.py", "승인대기_건수": "queue_board.py", "정체티켓_건수": "queue_board.py",
    "공부_상태": "study.html", "음악_상태": "music.html", "투자시세_상태": "invest.html",
}


def _tl_mesh_files() -> dict:
    """이미 있는 의존 매핑 state/dependency_mesh.json 1회 읽기(디스크 스캔 0). 실패하면 빈 dict."""
    if "files" not in _TL_MESH_CACHE:
        try:
            d = json.loads(_TL_MESH.read_text(encoding="utf-8"))
            _TL_MESH_CACHE["files"] = d.get("files") if isinstance(d, dict) and isinstance(d.get("files"), dict) else {}
        except Exception as e:  # noqa: BLE001
            _TL_MESH_CACHE["files"] = {}
            _TL_MESH_CACHE["err"] = str(e)[:80]
    return _TL_MESH_CACHE["files"]


def _tl_affected(anchor, files=None):
    """공간축: anchor 파일이 닿는 범위를 기존 의존 매핑(dependency_mesh.json)의 affected 에서 그대로 요약한다."""
    if not anchor:
        return None
    files = files if isinstance(files, dict) else _tl_mesh_files()
    ent = files.get(anchor)
    if not isinstance(ent, dict):
        return {"via": anchor, "source": "dependency_mesh", "count": 0, "items": [], "note": "매핑 없음"}
    aff = ent.get("affected") if isinstance(ent.get("affected"), list) else []
    return {"via": anchor, "source": "dependency_mesh", "kind": ent.get("kind"),
            "count": len(aff), "items": [str(x) for x in aff[:5]],
            "active_tickets": len(ent.get("active_tickets") or [])}


def _tl_changed(prev_sum: dict, cur_sum: dict) -> list:
    """직전 스냅샷 대비 바뀐 핵심 항목 최대 5개. 각 항목에 공간축 affected 1칸을 붙인다."""
    diffs = [k for k in _TL_ORDER if prev_sum.get(k) != cur_sum.get(k)]
    if not diffs:
        return []
    files = _tl_mesh_files()
    items = []
    for k in diffs[:5]:
        items.append({"item": k, "before": prev_sum.get(k), "after": cur_sum.get(k),
                      "affected": _tl_affected(_TL_ANCHOR.get(k), files)})
    return items


def _tl_past_top3(out: dict, now_ts: float) -> list:
    """PAST(만료·장기 방치) 상위 3건 — 이미 읽는 스냅샷 값 + 투자 상태 파일만 쓴다.
    인과축: cause_status(hypothesis/correlated/verified_cause/rejected) + evidence_ref 만 얇게 붙인다(증거 없이 확정 금지)."""
    cands = []
    ops = ((out.get("ops_8_indicators") or {}).get("indicators") or {}) if isinstance(out.get("ops_8_indicators"), dict) else {}
    aw = ops.get("1_approval_wait") if isinstance(ops, dict) else None
    if isinstance(aw, dict):
        oid, omin = aw.get("oldest_id"), aw.get("oldest_min")
        if oid and isinstance(omin, (int, float)) and not isinstance(omin, bool) and omin > 0:
            cands.append({"_age": float(omin) * 60.0,
                          "label": "승인 대기 %s" % oid,
                          "reason": "승인·결정 대기 %s건 중 가장 오래됨(열린 요청 %s건)" % (
                              aw.get("approval_tickets", "?"), aw.get("open_asks", "?")),
                          "age_or_until": "%d분 경과" % int(omin),
                          "cause_status": "hypothesis",
                          "evidence_ref": "N100_진단스냅샷.json#ops_8_indicators.indicators.1_approval_wait"})
    st = ops.get("2_stale_tickets") if isinstance(ops, dict) else None
    if isinstance(st, dict):
        for it in (st.get("items") or [])[:10]:
            if not isinstance(it, dict):
                continue
            age = it.get("age_min")
            if not isinstance(age, (int, float)) or isinstance(age, bool):
                continue
            cands.append({"_age": float(age) * 60.0,
                          "label": "정체 티켓 %s" % (it.get("id") or "?"),
                          "reason": "%s 상태로 기준 초과(대기 120분·진행 30분)" % (it.get("stage") or "?"),
                          "age_or_until": "%d분 경과" % int(age),
                          "cause_status": "hypothesis",
                          "evidence_ref": "N100_진단스냅샷.json#ops_8_indicators.indicators.2_stale_tickets"})
    try:
        ist = json.loads(_TL_INV_STATE.read_text(encoding="utf-8"))
        texp = ist.get("toss_exp") if isinstance(ist, dict) else None
        if isinstance(texp, (int, float)) and not isinstance(texp, bool) and texp < now_ts:
            errs = []
            try:
                iv = json.loads((_TL_DASH / "invest_state.json").read_text(encoding="utf-8"))
                tm = (((iv.get("summary") or {}).get("by_market") or {}).get("토스") or {})
                errs = [str(e) for e in (tm.get("errors") or [])][:1]
            except Exception as _e:  # noqa: BLE001
                errs = ["%s" % str(_e)[:60]]
            cands.append({"_age": now_ts - float(texp),
                          "label": "토스증권 토큰",
                          "reason": (errs[0] if errs else "토스 토큰 만료 뒤 갱신 실패")[:120],
                          "age_or_until": "%s 만료" % _tl_kst_iso(texp),
                          "cause_status": "correlated",
                          "evidence_ref": "invest/state.json#toss_exp; dashboard/invest_state.json#summary.by_market.토스.errors"})
    except Exception as _e:  # noqa: BLE001
        cands.append({"_age": 0.0, "_err": str(_e)[:60]})
    try:
        iq = (((out.get("user_slo_3") or {}).get("apps") or {}).get("invest_quote_fresh") or {})
        if isinstance(iq, dict) and iq.get("status") == "stale":
            la = iq.get("latest_at")
            cands.append({"_age": float(iq.get("latest_age_s") or 0),
                          "label": "투자 시세 스냅샷",
                          "reason": "신선도 기준 미달(마지막 갱신 %s)" % (la or "UNKNOWN"),
                          "age_or_until": str(la or "UNKNOWN"),
                          "cause_status": ("correlated" if isinstance(iq.get("failure"), int) and iq.get("failure") > 0
                                           else "hypothesis"),
                          "evidence_ref": "N100_진단스냅샷.json#user_slo_3.apps.invest_quote_fresh"})
    except Exception as _e:  # noqa: BLE001
        cands.append({"_age": 0.0, "_err": str(_e)[:60]})
    cands = [c for c in cands if c.get("label")]
    cands.sort(key=lambda c: c.get("_age", 0), reverse=True)
    res, seen = [], set()
    for c in cands:
        if c["label"] in seen:
            continue
        seen.add(c["label"])
        res.append({k: v for k, v in c.items() if not k.startswith("_")})
        if len(res) >= 3:
            break
    return res


def _tl_future_top3(out: dict, now_ts: float) -> list:
    """FUTURE(가장 가까운 예정·조건 대기) 상위 3건 — 대기 blocked 재개시각 + 투자 시세 다음 갱신 예약 + 코덱스 만료 마감."""
    items, errs = [], []
    wr = out.get("wait_ready_split") if isinstance(out.get("wait_ready_split"), dict) else {}
    for b in (wr.get("blocked") or []):
        if not isinstance(b, dict):
            continue
        reason = str(b.get("blocked_reason") or "")
        m = _TL_RE_RESUME.search(reason)
        if not m:
            continue
        raw = m.group(1).strip()[:80]
        tid = str(b.get("id") or b.get("name") or "?")
        dm = _TL_RE_DT.search(raw)
        placed = False
        if dm:
            try:
                dt = datetime.datetime(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)),
                                       int(dm.group(4) or 0), int(dm.group(5) or 0), tzinfo=_TL_KST)
                ts = dt.timestamp()
                when = "재개시각 " + dt.strftime("%Y-%m-%d %H:%M") + " KST"
                if ts >= now_ts:
                    items.append({"rank": (0, ts), "label": tid, "when_or_condition": when,
                                  "source": "wait_ready_split.blocked"})
                else:
                    items.append({"rank": (2, -ts), "label": tid,
                                  "when_or_condition": when + " 지남·차단 잔존",
                                  "source": "wait_ready_split.blocked"})
                placed = True
            except Exception as _e:  # noqa: BLE001
                errs.append(str(_e)[:60])
        if not placed:
            items.append({"rank": (1, 0), "label": tid, "when_or_condition": "재개 조건: " + raw,
                          "source": "wait_ready_split.blocked"})
    # 다음 투자 시세 갱신 예약(기존 invest-dashboard-refresh.timer 규칙 07:50 Mon..Sat · 16:10 Mon..Fri KST 와 같은 기준)
    try:
        now_dt = datetime.datetime.fromtimestamp(now_ts, _TL_KST)
        nxt = None
        for add in range(0, 8):
            d = (now_dt + datetime.timedelta(days=add)).date()
            wd = d.weekday()
            for hh, mi, maxwd in ((7, 50, 5), (16, 10, 4)):
                if wd <= maxwd:
                    c = datetime.datetime(d.year, d.month, d.day, hh, mi, tzinfo=_TL_KST)
                    if c.timestamp() > now_ts and (nxt is None or c < nxt):
                        nxt = c
        if nxt is not None:
            items.append({"rank": (0, nxt.timestamp()), "label": "투자 시세 다음 갱신",
                          "when_or_condition": nxt.strftime("%Y-%m-%d %H:%M") + " KST",
                          "source": "invest-dashboard-refresh.timer 규칙"})
    except Exception as _e:  # noqa: BLE001
        errs.append(str(_e)[:60])
    # 코덱스 무료 지원 만료 마감
    try:
        cf = out.get("codex_free_7d") if isinstance(out.get("codex_free_7d"), dict) else {}
        dl = str(cf.get("deadline") or "")
        if dl:
            dt = datetime.datetime.strptime(dl, "%Y-%m-%d").replace(tzinfo=_TL_KST)
            if dt.timestamp() > now_ts:
                items.append({"rank": (0, dt.timestamp()), "label": "코덱스 무료 지원 만료",
                              "when_or_condition": dl + " (D-%s)" % cf.get("d_day", "?"),
                              "source": "codex_free_7d.deadline"})
    except Exception as _e:  # noqa: BLE001
        errs.append(str(_e)[:60])
    items.sort(key=lambda x: x["rank"])
    res, seen = [], set()
    for it in items:
        if it["label"] in seen:
            continue
        seen.add(it["label"])
        res.append({"label": it["label"], "when_or_condition": it["when_or_condition"], "source": it["source"]})
        if len(res) >= 3:
            break
    return res


def _tl_sync_state() -> dict:
    """로컬에서 확인 가능한 N100/NAS 시각만 적는다. Drive 반영 시각은 로컬 기록이 없어 미확인(null)으로 정직 표기."""
    ss = {"n100_mtime": _tl_kst_iso(), "n100_path": str(OUT_JSON),
          "nas_mtime": None, "nas_path": str(_TL_NAS_SNAP), "nas_lag_sec": None,
          "drive_synced_at": None,
          "drive_note": "미확인 — drive_box_0token_sync.sh가 5분 주기로 rclone copyto만 하고 시각을 남기지 않아 로컬에서 확인 불가"}
    try:
        st = _TL_NAS_SNAP.stat()
        ss["nas_mtime"] = _tl_kst_iso(st.st_mtime)
        ss["nas_lag_sec"] = round(max(0.0, time.time() - st.st_mtime), 1)
    except Exception as e:  # noqa: BLE001
        ss["nas_error"] = str(e)[:60]
    # 261230 TIME_AXIS_CANON_META_V1: Drive 업로드 성공 기록(timeaxis_drive_sync_stamp.json)이 있으면 반영 시각·sha 를 적는다.
    #   drive_sha256 == canon_meta.sha256 이면 지금 스냅샷 내용이 그대로 Drive 에 올라가 있다는 뜻.
    try:
        _dst = json.loads(TA_DRIVE_STAMP.read_text(encoding="utf-8"))
        if isinstance(_dst, dict) and _dst.get("uploaded_at"):
            ss["drive_synced_at"] = _dst.get("uploaded_at")
            ss["drive_sha256"] = _dst.get("sha256")
            ss["drive_revision"] = _dst.get("revision")
            ss["drive_remote"] = _dst.get("remote")
            ss["drive_note"] = "drive_box_0token_sync.sh 업로드 성공 기록(timeaxis_drive_sync_stamp.json) · 지금 본문과 같은 내용인지 drive_sha256 == canon_meta.sha256 으로 확인"
    except Exception:  # noqa: BLE001
        pass
    return ss


def build_timeline(out: dict) -> dict:
    """시간축 NOW/PAST/FUTURE + 공간축 affected + 인과축 자리(cause_status·evidence_ref).
    직전 스냅샷은 덮어쓰기 전 OUT_JSON 에서 읽는다(별도 DB 0). 실패는 호출부에서 기본값으로 삼킨다."""
    prev = _tl_read_prev()
    cur_sum = _tl_summary(out)
    prev_sum = _tl_summary(prev)
    prev_rev = 0
    try:
        prev_rev = int((((prev.get("timeline") or {}).get("now") or {}).get("revision")) or 0)
    except Exception:  # noqa: BLE001
        prev_rev = 0
    ids = sorted(str(x.get("id")) for x in (out.get("in_progress") or []) if isinstance(x, dict) and x.get("id"))
    basis = dict(cur_sum)
    basis["진행중_목록"] = ids
    source_hash = hashlib.sha256(
        json.dumps(basis, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:12]
    now_ts = time.time()
    return {"schema": "timeline_now_v1", "flag": "TIMELINE_NOW_V1", "ok": True,
            "now": {"revision": prev_rev + 1,
                    "generated_at_kst": str(out.get("generated_at") or _tl_kst_iso()),
                    "source_hash": source_hash,
                    "changed_since_prev": _tl_changed(prev_sum, cur_sum)},
            "past_expired_top3": _tl_past_top3(out, now_ts),
            "future_due_top3": _tl_future_top3(out, now_ts),
            "sync_state": _tl_sync_state(),
            "causal_legend": {"hypothesis": "증상만 관측 — 원인 미검증",
                              "correlated": "기존 오류 기록이 같은 실패 호출을 가리킴(상관, 원인 확정 아님)",
                              "verified_cause": "기존 영수증·검증 기록이 원인을 확인함",
                              "rejected": "기존 기록이 후보 원인을 기각함"}}


def _tl_finalize(out: dict) -> None:
    """마지막 쓰기 뒤 sync_state 의 시각을 실제 파일 시각으로 다시 맞춘다(실패하면 timeline.finalize_error 만 남는다)."""
    tl = out.get("timeline") if isinstance(out.get("timeline"), dict) else None
    if not tl or tl.get("ok") is False:
        return
    tl["sync_state"] = _tl_sync_state()
    _write_out(OUT_JSON, json.dumps(out, ensure_ascii=False, indent=2))



# ---------- 261230 TIME_AXIS_CANON_META_V1: 정본 시간축 메타(produced_at·revision·sha256·freshness) ----------
#  새 DB·데몬 0 — 스냅샷 JSON 안에 canon_meta 1칸 + 판정 함수 timeaxis_state 1개만 더한다.
#  롤백(1초): TIME_AXIS_CANON_META_V1=0 → canon_meta 를 쓰지 않는다(옛 출력 그대로).
#  읽는 쪽은 timeaxis_state(doc, now) 로 지금 시각과 대조한다 — 오래된 자료는 NOW 가 아니라 STALE/UNKNOWN.
TA_META_FLAG = "TIME_AXIS_CANON_META_V1"
TA_SNAP_TTL_S = int(os.environ.get("TA_SNAP_TTL_S", "900") or 900)   # 스냅샷 5분 주기 × 3회 = 900초
TA_DRIVE_STAMP = STATE / "timeaxis_drive_sync_stamp.json"


def _ta_on() -> bool:
    return os.environ.get("TIME_AXIS_CANON_META_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _ta_parse_ts(v):
    """ISO 문자열 또는 epoch 숫자 → epoch 초. 못 읽으면 None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if not isinstance(v, str) or not v.strip():
        return None
    try:
        dt = datetime.datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return dt.timestamp()
    except Exception:  # noqa: BLE001
        return None


def _ta_body_sha(doc: dict) -> str:
    """canon_meta 를 뺀 본문의 정렬 JSON 해시(같은 내용 = 같은 해시)."""
    body = {k: v for k, v in (doc or {}).items() if k != "canon_meta"}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def timeaxis_state(doc, now=None, ttl_sec=None) -> dict:
    """정본 시간축 판정 — state: LIVE(지금) | STALE(기준 TTL 초과) | UNKNOWN(시각 없음·판정 불가).
    display 는 LIVE 일 때만 'NOW'. 과거 자료를 NOW 로 표시하지 않는다."""
    now_ts = time.time() if now is None else float(now)
    if not isinstance(doc, dict):
        return {"state": "UNKNOWN", "display": "UNKNOWN", "reason": "not_a_dict", "age_s": None,
                "ttl_sec": None, "produced_at": None, "revision": None, "sha256": None, "sha_matches": None}
    m = doc.get("canon_meta") if isinstance(doc.get("canon_meta"), dict) else {}
    produced_at = m.get("produced_at")
    pe = _ta_parse_ts(produced_at)
    src_meta = "canon_meta"
    if pe is None and not m:
        produced_at = doc.get("generated_at")
        pe = _ta_parse_ts(produced_at)
        src_meta = "generated_at_fallback" if pe is not None else "none"
    try:
        ttl = float(ttl_sec if ttl_sec is not None else (m.get("ttl_sec") or TA_SNAP_TTL_S))
    except Exception:  # noqa: BLE001
        ttl = float(TA_SNAP_TTL_S)
    out = {"state": "UNKNOWN", "display": "UNKNOWN", "reason": "", "age_s": None, "ttl_sec": ttl,
           "produced_at": produced_at, "revision": m.get("revision"), "sha256": m.get("sha256"),
           "sha_matches": None, "meta_source": src_meta, "kind": m.get("kind")}
    if pe is None:
        out["reason"] = "produced_at_missing_or_unparsable"
        return out
    age = round(now_ts - pe, 1)
    out["age_s"] = age
    if m.get("sha256"):
        try:
            out["sha_matches"] = (_ta_body_sha(doc) == m.get("sha256"))
        except Exception:  # noqa: BLE001
            out["sha_matches"] = None
    if age < -60:
        out["reason"] = "produced_at_in_future"
        return out
    if age > ttl:
        out["state"] = "STALE"
        out["display"] = "STALE"
        out["reason"] = "age_s %s > ttl_sec %s" % (age, ttl)
        return out
    out["state"] = "LIVE"
    out["display"] = "NOW"
    out["reason"] = "age_s %s <= ttl_sec %s" % (age, ttl)
    return out


def _ta_read_prev_meta() -> dict:
    """덮어쓰기 직전 스냅샷의 canon_meta(없으면 빈 dict) — revision 이어받기·prev_produced_at 기록용."""
    try:
        d = json.loads(OUT_JSON.read_text(encoding="utf-8"))
        m = d.get("canon_meta") if isinstance(d, dict) else None
        return m if isinstance(m, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _ta_attach_meta(out: dict, prev_meta: dict | None = None) -> dict:
    """스냅샷 본문에 canon_meta 1칸을 붙이고 sha256 을 계산한다(마지막 쓰기 직전에 호출)."""
    prev = prev_meta if isinstance(prev_meta, dict) else {}
    now_ts = time.time()
    meta = {
        "schema": "timeaxis_canon_meta_v1",
        "flag": TA_META_FLAG,
        "kind": "N100_진단스냅샷",
        "producer": "n100_diag_snapshot.py",
        "produced_at": _now_iso(),
        "produced_epoch": round(now_ts, 3),
        "revision": int(prev.get("revision") or 0) + 1,
        "prev_produced_at": prev.get("produced_at"),
        "prev_revision": prev.get("revision"),
        "ttl_sec": TA_SNAP_TTL_S,
        "expires_at": datetime.datetime.fromtimestamp(now_ts + TA_SNAP_TTL_S).astimezone().isoformat(timespec="seconds"),
        "freshness": "LIVE",
        "sha256": "",
        "sha_scope": "sort_keys json of snapshot body without canon_meta",
    }
    out["canon_meta"] = meta
    meta["sha256"] = _ta_body_sha(out)
    out["canon_meta"] = meta
    return meta


def build_board(out: dict) -> list[str]:
    qc = out.get("queue_counts", {}).get("data", {})
    pm = out.get("psi_mem", {}).get("data", {})
    ip = out.get("in_progress", []) or []
    # 261227 STATUS_PARSE_FAIL_GUARD_V1(=0 롤백): 조회 실패·결측을 0으로 표시하지 않고 ?(조회 실패)로
    if os.getenv("STATUS_PARSE_FAIL_GUARD_V1", "1").strip() != "0":
        _qr = out.get("queue_counts") if isinstance(out.get("queue_counts"), dict) else {}
        _pr = out.get("psi_mem") if isinstance(out.get("psi_mem"), dict) else {}
        _q_ok = _qr.get("ok") is True and isinstance(_qr.get("data"), dict)
        qc = _qr.get("data") if _q_ok else {}
        pm = _pr.get("data") if isinstance(_pr.get("data"), dict) else {}
        def _g(v, default="?"):
            return v if isinstance(v, (int, float)) and not isinstance(v, bool) else default
        _q_vals = [_g(qc.get(k)) for k in ("대기", "진행중", "보류", "완료")]
        _q_suffix = "" if _q_ok else " (조회 실패)"
        _cpu_txt = _g((pm.get("psi_some_avg10") or {}).get("cpu"))
        _mem_kb = pm.get("mem_available_kb")
        _mem_txt = ("%dMB" % (int(_mem_kb) // 1024)) if (isinstance(_mem_kb, (int, float)) and not isinstance(_mem_kb, bool)) else "?MB"
    else:
        _q_vals = [qc.get('대기','?'), qc.get('진행중','?'), qc.get('보류','?'), qc.get('완료','?')]
        _q_suffix = ""
        _cpu_txt = pm.get('psi_some_avg10',{}).get('cpu','?')
        _mem_txt = "%dMB" % (int(pm.get('mem_available_kb',0))//1024)
    lines = []
    bc = out.get("boss_card_3line")
    if isinstance(bc, dict) and bc.get("ok") and isinstance(bc.get("lines"), list) and len(bc["lines"]) == 3:
        lines.extend(["## 퇴근길 3줄 결재 카드"] + [f"- {ln}" for ln in bc["lines"]] + [""])
    _aec = out.get("approval_escalation_card")
    _aec_extra = 0
    if isinstance(_aec, dict) and _aec.get("active") is True and isinstance(_aec.get("lines"), list) and _aec["lines"]:
        _aec_block = ["## 승인 대기 24h 초과 에스컬레이션"] + [f"- {ln}" for ln in _aec["lines"]] + [""]
        lines.extend(_aec_block)
        _aec_extra = len(_aec_block)
    _wrs = out.get("wait_ready_split")
    _wrs_txt = ""
    if isinstance(_wrs, dict) and isinstance(_wrs.get("runnable_count"), int):
        if _wrs.get("archived_excluded"):     # 정본: 아카이브는 총계 밖(제외) — 괄호 합 = 대기 정본값
            _wrs_txt = f" (실행 {_wrs.get('runnable_count')} · 승인/조건 {_wrs.get('ready_false_count')}"
            if isinstance(_wrs.get("archived_count"), int) and _wrs["archived_count"] > 0:
                _wrs_txt += f" · 아카이브 {_wrs['archived_count']} 제외"
            _wrs_txt += ")"
        else:
            _wrs_txt = f" (실행 {_wrs.get('runnable_count')} · 승인/조건 {_wrs.get('ready_false_count')} · 아카이브 {_wrs.get('archived_count')})"
    lines += [
        f"# 📋 N100 오늘의 공통 상황판 ({out.get('generated_at')})",
        f"- **큐**: 대기 {_q_vals[0]}{_wrs_txt} · 진행중 {_q_vals[1]} · 보류 {_q_vals[2]} · 완료 {_q_vals[3]}{_q_suffix}",
        f"- **부하/메모리**: CPU some {_cpu_txt}% · 가용메모리 {_mem_txt}",
    ]
    _vdc = out.get("valid_done_canon")
    _recheck_line = False
    if isinstance(_vdc, dict) and isinstance(_vdc.get("buckets"), dict):
        _vb = _vdc["buckets"]
        lines.append(
            "- **유효완료 4칸(24h 정본)**: 설치 완료 %d · 재사용 %d · 검토 보관 %d · 실패 %d → 유효완료 %d / 24h 완료 %d (완료시각 기준 · mtime 바뀐 옛 완료 %d건 제외)" % (
                _vb.get("설치 완료", 0), _vb.get("재사용", 0), _vb.get("검토 보관", 0), _vb.get("실패", 0),
                _vdc.get("valid_done", 0), _vdc.get("total_24h", 0), _vdc.get("skipped_stale_mtime", 0)))
    # 261229 마스터44 슬롯1 #5: 하루 뒤 재검사(verify_l4) 실패 건 자동 표시 — 같은 정본 스캔(factory_five_lights)에서 센 값.
    _rck = _vdc.get("recheck") if isinstance(_vdc, dict) else None
    if isinstance(_rck, dict):
        lines.append(
            "- **하루 뒤 재검사**: 실패 %d · 미확인 %d · 재검사 불가 %d · 대기 %d · 통과 %d — 실패는 완료를 되돌리지 않고 후속 %s 로 연결 · 재점검: queue_board.py recheck (5분 회차 자동)"
            % (_rck.get("실패", 0), _rck.get("미확인", 0), _rck.get("재검사 불가", 0),
               _rck.get("대기", 0), _rck.get("통과", 0), _rck.get("실패_후속", "261226-P1-ERROR-TO-GATE-LOOP")))
        _recheck_line = True
    lines += [
        "- **진행중 담당**: " + (", ".join(f"{x.get('id','?')}({x.get('assignee') or x.get('owner') or '?'})" for x in ip[:8]) or "없음"),
        "- **최근 완료 5건**: " + ", ".join(x["file"][:35] for x in out.get("recent_done_5", [])[:5]),
        "- **막힌 티켓 5건**: " + (", ".join(x[:35] for x in out.get("recent_blocked_5", [])[:5]) or "없음"),
        "- **최근 사내연락망 5건**:",
    ]
    for b in out.get("recent_team_bus_15", [])[:5]:
        lines.append(f"  - [{b.get('from','?')}→{b.get('to','?')}] {b.get('msg','')[:70]}")
    td = out.get("throughput_delta")
    if isinstance(td, dict) and td.get("summary"):
        lines.append(f"- **효과 성적표(24h)**: {td.get('summary')}")
    dn = out.get("day_n_trend")
    if isinstance(dn, dict) and dn.get("one_line"):
        _dnl = dn.get("one_line")
        if isinstance(out.get("valid_done_canon"), dict):   # 261229-P2B: 하단=추세 경고(Day-N 임계) 로 이름 구분
            _dnl = re.sub(r"경고 (\d+)건", r"추세 경고 \1건", _dnl, count=1)
            _dnl = _dnl.replace("· 경고 없음", "· 추세 경고 없음")
        lines.append(f"- **Day-N 추세**: {_dnl}")
    c7 = out.get("codex_free_7d")
    if isinstance(c7, dict) and c7.get("line"):
        lines.append(f"- **7일 자립 합격표**: {c7.get('line')}")
    ns = out.get("nas_structure")
    if isinstance(ns, dict) and ns.get("ok"):
        lines.append(
            f"- **NAS 구조**: 폴더 {ns.get('dir_count')} · 깨진 참조 {ns.get('concrete_broken_count')}건"
            f"(전체 {ns.get('broken_ref_count')} · 자리표시 {ns.get('placeholder_broken_count', 0)} · 시험·백업 {ns.get('nonlive_broken_count', 0)})"
        )
    if isinstance(out.get("valid_done_canon"), dict):   # 261229-P2B: 유효완료 4칸 정본 줄 1줄 추가(21→22, NAS 줄 보존)
        return lines[:(23 if _recheck_line else 22) + _aec_extra]     # 261229 슬롯1 #5: 하루 뒤 재검사 줄 1줄(+1)
    return lines[:21 + _aec_extra]  # 261228 구조개선-25: Day-N 추세 1줄 추가(20→21, NAS 줄 보존)



# ---------- 261230 §12.5① 주간 자기 진단 3숫자 (읽기 전용 · 0토큰 · 새 DB/데몬 0) ----------
# ① 예외 부담 = 활성 임시 스위치(state/env_switch_expiry.json total_active) + 수동 우회(state/compound_bypass_audit.json total_hits)
# ② 재사용률 = 완료 영수증(state/work_core_runs/run_*.json) skill_real_use 실측 — core_kit._weekly_reuse_measured_line 과 같은 규칙
# ③ 무개입 성공률 = queue.db events 전이 축약(연속 중복·제외 토글 제거) 뒤 첫 진행중 1회→완료, 완료 뒤 재지시/재개 없음
# 표본이 MIN_WEEKLY_SAMPLE 미만이거나 원본이 없으면 값을 None·status UNKNOWN(미확인)으로 두고 0 으로 채우지 않는다.
# 롤백(1초): WEEKLY_SELF_DIAG_V1=0 → 스냅샷에 weekly_self_diag 키를 붙이지 않는다(기본 0 = 이미 OFF).
#            CLI --weekly-diag 는 읽기 전용 함수만 부르며 아무것도 쓰지 않는다.
MIN_WEEKLY_SAMPLE = 20
WEEKLY_SELF_DIAG_SCHEMA = "weekly_self_diag_v1"


def _wsd_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _wsd_num(v):
    if isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _wsd_queue_db(h):
    for p in (h / "queue.db", h / "state" / "queue.db", h / "local_queue" / "백로그_큐" / "queue.db"):
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def build_weekly_self_diag(home=None, days=7, now=None) -> dict:
    h = pathlib.Path(home) if home else (HOME / ".hermes")
    now_ts = time.time() if now is None else float(now)
    days = max(1, int(days))
    cutoff = now_ts - days * 86400.0
    out = {
        "schema": WEEKLY_SELF_DIAG_SCHEMA, "ok": True, "flag": "WEEKLY_SELF_DIAG_V1",
        "generated_at": datetime.datetime.fromtimestamp(now_ts).astimezone().isoformat(timespec="seconds"),
        "window_days": days, "min_sample": MIN_WEEKLY_SAMPLE,
        "numbers": {}, "display_lines": [], "unknown": [],
    }

    # ① 예외 부담 — 활성 임시 스위치 + 수동 우회
    sw = _wsd_json(h / "state" / "env_switch_expiry.json") or {}
    bp = _wsd_json(h / "state" / "compound_bypass_audit.json") or {}
    sw_active = _wsd_num(sw.get("total_active"))
    sw_expired = _wsd_num(sw.get("expired_count"))
    bp_hits = _wsd_num(bp.get("total_hits"))
    ex = {"label": "예외 부담", "direction": "down", "status": "OK", "value": None,
          "switches_active": sw_active, "switches_expired": sw_expired,
          "manual_bypass_hits": bp_hits,
          "sources": ["state/env_switch_expiry.json", "state/compound_bypass_audit.json"],
          "updated": sw.get("updated") or ""}
    if sw_active is None and bp_hits is None:
        ex["status"] = "UNKNOWN"
        ex["reason"] = "원본 상태파일 없음·필드 없음"
    elif sw_active is None or bp_hits is None:
        ex["status"] = "PARTIAL"
        ex["reason"] = "원본 2개 중 1개만 확인"
    else:
        ex["value"] = sw_active + bp_hits
    out["numbers"]["exception_burden"] = ex

    # ② 재사용률 — 완료 영수증 skill_real_use 실측 (core_kit 과 같은 규칙)
    rdir = h / "state" / "work_core_runs"
    measured = counted = unmeasured = 0
    try:
        runs = sorted(rdir.glob("run_*.json"))
    except Exception:  # noqa: BLE001
        runs = []
    for p in runs:
        try:
            if p.stat().st_mtime < cutoff:
                continue
            d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        except Exception:  # noqa: BLE001
            continue
        if not isinstance(d, dict):
            continue
        sru = d.get("skill_real_use")
        if not isinstance(sru, dict) or sru.get("measured") is not True:
            unmeasured += 1
            continue
        measured += 1
        try:
            cn = int(sru.get("counted_n") or 0)
        except (TypeError, ValueError):
            cn = 0
        if cn > 0:
            counted += 1
    lookups = 0
    try:
        llog = h / "state" / "parts_lookup_log.jsonl"
        if llog.is_file():
            for ln in llog.read_text(encoding="utf-8", errors="ignore").splitlines()[-2000:]:
                try:
                    if float(json.loads(ln).get("ts") or 0) >= cutoff:
                        lookups += 1
                except Exception:  # noqa: BLE001
                    continue
    except OSError:
        pass
    ru = {"label": "재사용률", "direction": "up", "status": "OK", "value": None,
          "measured": measured, "counted": counted, "unmeasured": unmeasured, "lookups": lookups,
          "sources": ["state/work_core_runs/run_*.json skill_real_use", "state/parts_lookup_log.jsonl"]}
    if measured < MIN_WEEKLY_SAMPLE:
        ru["status"] = "UNKNOWN"
        ru["reason"] = "실측 표본 %d건 < %d" % (measured, MIN_WEEKLY_SAMPLE)
    else:
        ru["value"] = round(counted * 100.0 / measured, 1)
    out["numbers"]["reuse_rate"] = ru

    # ③ 무개입 성공률 — queue.db 전이 축약: 첫 진행중 1회 → 완료, 완료 뒤 재지시·재개 없음
    ni = {"label": "무개입 성공률", "direction": "up", "status": "OK", "value": None,
          "clean": 0, "retry": 0, "reopen": 0, "sample": 0,
          "sources": ["queue.db events(kind=transition)"]}
    qdb = _wsd_queue_db(h)
    seq = None
    if qdb is None:
        ni["status"] = "UNKNOWN"
        ni["reason"] = "queue.db 없음"
    else:
        try:
            import sqlite3 as _wsd_sqlite3
            con = _wsd_sqlite3.connect("file:%s?mode=ro" % str(qdb), uri=True, timeout=1.5)
            seq = {}
            try:
                cur = con.execute(
                    "SELECT ticket_id, detail FROM events WHERE kind='transition' AND ts > ? ORDER BY seq",
                    (cutoff,))
                for tid, det in cur:
                    s = str(det or "").split(" ", 1)[0]
                    if not tid or not s or s == "제외":
                        continue
                    v = seq.setdefault(str(tid), [])
                    if not v or v[-1] != s:
                        v.append(s)
            finally:
                con.close()
        except Exception as e:  # noqa: BLE001
            seq = None
            ni["status"] = "UNKNOWN"
            ni["reason"] = "queue.db 읽기 실패: %s: %s" % (type(e).__name__, str(e)[:80])
    if seq is not None:
        clean = retry = reopen = 0
        for v in seq.values():
            if "완료" not in v or "진행중" not in v:
                continue
            i = v.index("완료")
            pre, post = v[:i], v[i + 1:]
            if any(s in ("대기", "진행중", "보류") for s in post):
                reopen += 1
            elif sum(1 for s in pre if s == "진행중") > 1:
                retry += 1
            else:
                clean += 1
        sample = clean + retry + reopen
        ni.update({"clean": clean, "retry": retry, "reopen": reopen, "sample": sample})
        if sample < MIN_WEEKLY_SAMPLE:
            ni["status"] = "UNKNOWN"
            ni["reason"] = "표본 %d건 < %d" % (sample, MIN_WEEKLY_SAMPLE)
        else:
            ni["value"] = round(clean * 100.0 / sample, 1)
    out["numbers"]["no_intervention_success_rate"] = ni

    # 사람이 읽는 3줄 + 미확인 목록
    labels = {"exception_burden": "① 예외 부담", "reuse_rate": "② 재사용률",
              "no_intervention_success_rate": "③ 무개입 성공률"}
    lines = []
    for key in ("exception_burden", "reuse_rate", "no_intervention_success_rate"):
        n = out["numbers"][key]
        if n.get("status") == "OK" and n.get("value") is not None:
            if key == "exception_burden":
                lines.append("① 예외 부담 %d (임시 스위치 %d · 수동 우회 %d) ↓" % (
                    n["value"], n.get("switches_active") or 0, n.get("manual_bypass_hits") or 0))
            elif key == "reuse_rate":
                lines.append("② 재사용률 %.1f%% (실측 %d/%d · 조회 %d) ↑" % (
                    n["value"], n["counted"], n["measured"], n.get("lookups") or 0))
            else:
                lines.append("③ 무개입 성공률 %.1f%% (첫 완료 %d/%d · 재시도 %d · 재개 %d) ↑" % (
                    n["value"], n["clean"], n["sample"], n["retry"], n["reopen"]))
        else:
            out["unknown"].append(key)
            lines.append("%s %s — %s" % (labels[key], n.get("status", "UNKNOWN"),
                                         n.get("reason") or "미확인"))
    out["display_lines"] = lines
    out["status"] = "OK" if not out["unknown"] else "UNKNOWN"
    return out


def _snap_local_readonly_fallback_on() -> bool:
    """261231-687: ENV SNAP_LOCAL_READONLY_FALLBACK_V1=0 이면 1초 즉시 롤백."""
    return os.environ.get("SNAP_LOCAL_READONLY_FALLBACK_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _is_http_403(primary) -> bool:
    if not isinstance(primary, dict):
        return False
    if primary.get("http_status") == 403:
        return True
    err = str(primary.get("error") or "")
    return "403" in err or "Forbidden" in err


def _local_core_lock_status() -> dict:
    """Read local core_lock status strictly read-only without mutating lock state."""
    try:
        scripts_dir = os.path.dirname(os.path.abspath(__file__))
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import core_lock as _cl
        st = _cl.status()
        if isinstance(st, dict) and st.get("ok") is True:
            return st
    except Exception:  # noqa: BLE001
        pass
    log_path = STATE / "core_lock_log.jsonl"
    res_path = STATE / "core_lock_reservations.json"
    live: dict = {}
    if log_path.is_file():
        for ln in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            f = ev.get("file")
            if not f:
                continue
            if ev.get("action") == "unlock":
                live[f] = ev
            elif ev.get("action") == "relock":
                live.pop(f, None)
    rows = [{"file": f, "who": r.get("who"), "why": r.get("why")} for f, r in live.items()]
    reservations = []
    if res_path.is_file():
        try:
            rd = json.loads(res_path.read_text(encoding="utf-8", errors="replace"))
            recs = rd.get("reservations") or {}
            if isinstance(recs, dict):
                reservations = [{"file": f, "who": v.get("who"), "why": v.get("why"), "deadline": v.get("deadline")}
                                for f, v in recs.items() if isinstance(v, dict)]
        except Exception:  # noqa: BLE001
            pass
    return {"ok": True, "open_count": len(rows), "open": rows,
            "reservations_count": len(reservations), "reservations": reservations}


def _acquire_core_lock_status(primary):
    """Keep a successful core_lock_status response or fall back to local read-only state (0 retries)."""
    if not _snap_local_readonly_fallback_on():
        return primary
    if isinstance(primary, dict) and primary.get("ok") is True:
        return primary
    try:
        loc = _local_core_lock_status()
    except Exception:  # noqa: BLE001
        return primary
    if not isinstance(loc, dict) or loc.get("ok") is not True:
        return primary
    is_403 = _is_http_403(primary)
    return {
        "ok": True,
        "action": "core_lock_status",
        "source": "local_readonly",
        "upstream_403": is_403,
        "upstream_error": "upstream_403" if is_403 else "diag_failed",
        "open_count": int(loc.get("open_count") or 0),
        "open": loc.get("open") or [],
        "reservations_count": int(loc.get("reservations_count") or 0),
        "reservations": loc.get("reservations") or [],
        "data": loc,
    }


def build_approval_escalation_card(ops_indicators: dict | None, now: float | None = None) -> dict:
    """261231-687: 승인 대기 24h(1,440분) 초과 티켓 요약 카드 — 조용 시간(00:00~06:00 KST) 제외."""
    now_ts = time.time() if now is None else float(now)
    kst = datetime.timezone(datetime.timedelta(hours=9))
    dt_kst = datetime.datetime.fromtimestamp(now_ts, tz=kst)
    quiet_hours = 0 <= dt_kst.hour < 6
    ind = (ops_indicators or {}).get("indicators") if isinstance(ops_indicators, dict) else {}
    aw = (ind or {}).get("1_approval_wait") if isinstance(ind, dict) else {}
    items = [x for x in ((aw or {}).get("items") or []) if isinstance(x, dict) and x.get("escalated") is True]
    if not items and isinstance(aw, dict):
        oid, omin = aw.get("oldest_id"), aw.get("oldest_min")
        if oid and isinstance(omin, (int, float)) and not isinstance(omin, bool) and float(omin) > 1440.0:
            items = [{"id": oid, "elapsed_min": float(omin), "escalated": True}]
    if not items:
        return {"ok": True, "active": False, "quiet_hours": quiet_hours, "suppressed": False,
                "quiet_window": "00:00~06:00", "escalated_count": 0, "items": [], "lines": [], "text": ""}
    if quiet_hours:
        return {"ok": True, "active": False, "quiet_hours": True, "suppressed": True,
                "reason": "quiet_hours_00_06", "quiet_window": "00:00~06:00",
                "escalated_count": len(items), "items": items, "lines": [], "text": ""}
    lines = ["승인 대기 24h 초과 에스컬레이션 %d건: %s" % (
        len(items), ", ".join("%s(%d분)" % (x.get("id", "?"), int(x.get("elapsed_min") or 0)) for x in items[:5]))]
    return {"ok": True, "active": True, "quiet_hours": False, "suppressed": False,
            "quiet_window": "00:00~06:00", "escalated_count": len(items),
            "items": items, "lines": lines, "text": "\n".join(lines)}


def _acquire_psi_mem(primary):
    """Keep a successful diagnostic response or sample this host on failure."""
    if not _snap_local_readonly_fallback_on():
        return primary
    if os.getenv("PSI_MEM_LOCAL_FALLBACK_V1", "1").strip() == "0":
        return primary
    if isinstance(primary, dict) and primary.get("ok") is True:
        return primary
    try:
        pressure = {}
        for name in ("cpu", "memory", "io"):
            lines = (pathlib.Path("/proc/pressure") / name).read_text().splitlines()
            some = next(line for line in lines if line.startswith("some "))
            value = float(re.search(r"\bavg10=(\d+(?:\.\d+)?)\b", some)[1])
            if not 0 <= value <= 100:
                return primary
            pressure[name] = value
        info = pathlib.Path("/proc/meminfo").read_text()
        available = int(re.search(r"^MemAvailable:\s+(\d+) kB$", info, re.M)[1])
    except (OSError, ValueError, StopIteration, TypeError):
        return primary
    is_403 = _is_http_403(primary)
    return {"ok": True, "action": "psi_mem", "source": "local_proc",
            "upstream_403": is_403,
            "upstream_error": "upstream_403" if is_403 else "diag_failed",
            "data": {"psi_some_avg10": pressure, "mem_available_kb": available}}


def build_snapshot(dry_run: bool = False) -> dict:
    tok = _read_token()
    out: dict = {"generated_at": _now_iso()}
    # 261230 TIME_AXIS_CANON_META_V1: 덮어쓰기 전 직전 정본의 canon_meta 를 읽어 revision 을 잇는다(새 DB 0).
    _ta_prev_meta = _ta_read_prev_meta() if _ta_on() else {}
    for act in ("queue_counts", "psi_mem", "core_lock_status"):
        out[act] = _diag(tok, act)

    # [261229 슬롯2] QUEUE_COUNTS_LOCAL_FALLBACK_V1(기본 1, 롤백 =0): /diag/readonly TTL 만료 등으로
    #   queue_counts 가 ok!=True 이거나 대기·진행중·보류·완료 4필드가 int 가 아니면 같은 호스트 큐 폴더를
    #   직접 센다(diag queue_counts 와 같은 규칙·읽기 전용). consistency 의 queue_counts_unavailable 오탐 제거.
    out["queue_counts"] = _acquire_queue_counts(tok, out.get("queue_counts"))
    out["psi_mem"] = _acquire_psi_mem(out.get("psi_mem"))
    out["core_lock_status"] = _acquire_core_lock_status(out.get("core_lock_status"))

    # [261229 슬롯2] WAIT_READY_SPLIT_V1(기본 1, 롤백 =0): 대기/ 를 실행(ready:true)과 승인·조건 대기(ready:false)로 분리
    if os.environ.get("WAIT_READY_SPLIT_V1", "1").strip() != "0":
        try:
            out["wait_ready_split"] = build_wait_ready_split()
        except Exception as e:  # noqa: BLE001
            out["wait_ready_split"] = {"ok": False, "error": str(e)[:120]}

    done_files = sorted((QBASE / "완료").rglob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:5]
    out["recent_done_5"] = [
        {"file": p.name,
         "mtime": datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%m-%d %H:%M")}
        for p in done_files
    ]

    # Detailed completion receipt markdown for Gemini/Codex cross-review
    md_lines = [f"# N100 최근 완료 영수증 ({out['generated_at']})", ""]
    for df in done_files:
        txt = df.read_text(encoding="utf-8", errors="replace")
        tail = txt[-700:] if len(txt) > 700 else txt
        md_lines.append(f"## {df.name}")
        md_lines.append(tail.strip())
        md_lines.append("")
    if not dry_run:
        _write_out(OUT_RECEIPT, "\n".join(md_lines))

    wait_files = sorted((QBASE / "대기").glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
    blocked = []
    for wf in wait_files:
        head = wf.read_text(encoding="utf-8", errors="replace")[:700]
        if 'ready: "false"' in head or "ready: false" in head:
            blocked.append(wf.name)
        if len(blocked) >= 5:
            break
    out["recent_blocked_5"] = blocked

    workers_summary = {}
    if WORKER_STATUS.is_dir():
        for wf in sorted(WORKER_STATUS.glob("*.json")):
            try:
                wd = json.loads(wf.read_text(encoding="utf-8"))
                workers_summary[wf.stem] = {
                    "status": wd.get("status"),
                    "role": wd.get("role", "executor"),
                    "ticket": wd.get("ticket", wd.get("current_ticket", "")),
                }
            except Exception:  # noqa: BLE001
                pass
    out["team_workers"] = workers_summary

    # 261227-BOTTLENECK-4-FIX ①: 진행중 일감 + 담당자 1칸
    try:
        out["in_progress"] = build_in_progress()
        out["in_progress_count"] = len(out["in_progress"])
    except Exception as e:  # noqa: BLE001
        out["in_progress"] = []
        out["in_progress_count"] = 0
        out["in_progress_err"] = str(e)[:80]

    # 261227-BOTTLENECK-4-FIX ③: recent_team_bus_15 실제 스키마 매핑
    try:
        out["recent_team_bus_15"] = build_recent_team_bus()
    except Exception as e:  # noqa: BLE001
        out["recent_team_bus_err"] = str(e)[:80]

    # 261227 ZERO_TOKEN_POLL_REPLACE_V1 ③: 8대 결정론 지표(롤백 =0)
    if _ztpr_on():
        try:
            out["ops_8_indicators"] = build_ops_8_indicators()
        except Exception as e:  # noqa: BLE001
            out["ops_8_indicators"] = {"ok": False, "error": str(e)[:120]}
    if _snap_local_readonly_fallback_on():
        try:
            out["approval_escalation_card"] = build_approval_escalation_card(out.get("ops_8_indicators"))
        except Exception as e:  # noqa: BLE001
            out["approval_escalation_card"] = {"ok": False, "error": str(e)[:120]}
    # 261228 EFFECT_SCORECARD_V1 ③: 하루 1장 효과 성적표(최근 24h vs 직전 24h) — =0 이면 건너뛴다
    if _esc_on():
        try:
            out["throughput_delta"] = build_throughput_delta(
                psi_data=(out.get("psi_mem") or {}).get("data"))
        except Exception as e:  # noqa: BLE001
            out["throughput_delta"] = {"ok": False, "error": str(e)[:120]}
    # 261228 DAY_N_TREND_V1 (구조개선-25): Day-0 기준선 대비 추세·경고 — =0 이면 건너뛴다
    if _dayn_on():
        try:
            out["day_n_trend"] = build_day_n_trend(out=out, dry_run=dry_run)
        except Exception as e:  # noqa: BLE001
            out["day_n_trend"] = {"ok": False, "error": str(e)[:120]}
    # 261228 CODEX_FREE_7D_TRACK_V1 (#120): 코덱스 없이 7일 자립 합격표 — =0 이면 건너뛴다
    if _cf7_on():
        try:
            out["codex_free_7d"] = build_codex_free_7d(dry_run=dry_run)
        except Exception as e:  # noqa: BLE001
            out["codex_free_7d"] = {"ok": False, "error": str(e)[:120]}
    # 261228 BOSS_CARD_WIRE_V1: 퇴근길 3줄 결재 카드 — =0 이면 건너뛴다
    if _boss_card_on():
        out["boss_card_3line"] = build_boss_card_3line(out)
    # 261229-P2B VALID_DONE_CANON_V1: 유효완료 4칸 정본 — 신호등과 같은 함수 1곳만 읽는다(=0 롤백)
    _vdc = _valid_done_canon()
    if _vdc:
        out["valid_done_canon"] = _vdc
        _bc = out.get("boss_card_3line")
        _td = out.get("throughput_delta") if isinstance(out.get("throughput_delta"), dict) else {}
        _tot = _vdc.get("total_24h", 0)
        _prev_tot = _td.get("done_prev_24h") if _td.get("done_24h") == _tot else None
        _delta = (_tot - _prev_tot) if isinstance(_prev_tot, int) else None
        if isinstance(_bc, dict) and isinstance(_bc.get("lines"), list) and _bc["lines"]:
            _bc["lines"][0] = _vd_fix_card_line(_bc["lines"][0], _tot, _delta)
            if isinstance(_bc.get("text"), str) and _bc["text"]:
                _bc["text"] = _vd_fix_card_line(_bc["text"], _tot, _delta)
    # 261228 NAS_RESCAN_V1: NAS 구조 재스캔·깨진 참조 — =0 이면 건너뛴다(옛 출력과 동일)
    if _nas_rescan_on():
        try:
            out["nas_structure"] = build_nas_structure(dry_run=dry_run)
        except Exception as e:  # noqa: BLE001
            out["nas_structure"] = {"ok": False, "error": str(e)[:120]}
    # 261229 STATS_LAYER_V1: 최소 통계 레이어(stats_core 24h 4필드 집계) — 롤백 STATS_LAYER_V1=0.
    if os.environ.get("STATS_LAYER_V1", "1").strip().lower() not in ("0", "false", "off", "no", ""):
        try:
            import stats_core as _sl_sc
            out["stats_layer"] = _sl_sc.build_stats_layer()
        except Exception as e:  # noqa: BLE001
            out["stats_layer"] = {"ok": False, "error": str(e)[:120]}
    # 261229 canon355_s4 USER_SLO3_V1: 사용자 행동 SLO 3칸 + boss_card 정본 4칸 정렬(읽기 전용, USER_SLO3_V1=0 롤백)
    if _user_slo3_on():
        try:
            out["user_slo_3"] = build_user_slo_3(out)
        except Exception as e:  # noqa: BLE001
            out["user_slo_3"] = {"schema": "user_slo_3_v1", "flag": "USER_SLO3_V1", "ok": False,
                                 "error": str(e)[:120], "apps": {}}
        try:
            _build_canon4(out)
        except Exception as e:  # noqa: BLE001
            out["boss_card_canon4"] = {"schema": "boss_card_canon4_v1", "ok": False, "aligned": False,
                                       "error": str(e)[:120]}
    # 261230 §12.5①: 주간 자기 진단 3숫자(예외 부담·재사용률·무개입 성공률) — 기본 OFF.
    # WEEKLY_SELF_DIAG_V1=1 일 때만 스냅샷에 weekly_self_diag 키를 붙인다(읽기 전용 함수).
    if os.environ.get("WEEKLY_SELF_DIAG_V1", "1").strip().lower() not in ("0", "false", "off", "no", ""):
        try:
            out["weekly_self_diag"] = build_weekly_self_diag()
        except Exception as e:  # noqa: BLE001
            out["weekly_self_diag"] = {"schema": WEEKLY_SELF_DIAG_SCHEMA, "ok": False, "error": str(e)[:120]}
    if not dry_run:
        _refresh_volatile_counts(out, tok)
    # 261230 TIMELINE_NOW_V1: 덮어쓰기 전 기존 스냅샷을 직전값으로 읽어 now/PAST/FUTURE/sync + 공간축 affected + 인과축 자리를 만든다.
    if _tl_on():
        try:
            out["timeline"] = build_timeline(out)
        except Exception as _tle:  # noqa: BLE001
            out["timeline"] = {"schema": "timeline_now_v1", "flag": "TIMELINE_NOW_V1", "ok": False,
                               "error": str(_tle)[:120]}
    # 261230 STRUCT_AUDIT_10GAPS g05: 스냅샷·보스카드 일관성 가드(관측 전용 · 실패해도 스냅샷 무영향)
    # 롤백(1초): ENV=0 또는 STRUCT_10GAPS_V1=0 → g05.is_enabled()=False → 이 키를 붙이지 않는다.
    try:
        import importlib as _s10_im
        _s10_sd = os.path.dirname(os.path.abspath(__file__))
        if _s10_sd not in sys.path:
            sys.path.insert(0, _s10_sd)
        _s10_g05 = _s10_im.import_module("zr_modules.struct_10gaps.g05_snapshot_consistency_guard")
        if _s10_g05.is_enabled():
            out["struct_10gaps_g05"] = _s10_g05.check_snapshot_consistency(out, now_iso=_now_iso())
    except Exception:
        pass
    if not dry_run:
        _write_out(OUT_BOARD, "\n".join(build_board(out)))
        _write_out(OUT_JSON, json.dumps(out, ensure_ascii=False, indent=2))
    # 261227-TOOLS-81-100-TOP6-WIRE #95: 대형 스냅샷(실측 21KB)의 슬림 사본을 jq 스트리밍 필터로 만든다.
    if (not dry_run) and os.environ.get("JSON_SLIM_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            import json_slim as _json_slim
            _jq = _SNAP_SLIM_JQ
            if out.get("throughput_delta") is not None:
                _jq = _jq[:-1] + ", throughput_delta: (.throughput_delta // null)}"
            if out.get("day_n_trend") is not None:
                _jq = _jq[:-1] + ", day_n_trend: (.day_n_trend // null)}"
            if out.get("boss_card_3line") is not None:
                _jq = _jq[:-1] + ", boss_card_3line: (.boss_card_3line // null)}"
            if out.get("nas_structure") is not None:
                _jq = _jq[:-1] + ", nas_structure: (.nas_structure // null)}"
            _json_slim.slim_file(str(OUT_JSON), jq_filter=_jq, out_path=str(OUT_SLIM))
        except Exception:
            pass
    # 261227 WAVE3 T33: 같은 시각 스냅샷 일관성 체크(시각 일치·카운트 항등식·신선도).
    #   롤백 WAVE3_SNAPSHOT_CONSISTENCY_V1=0 → 이 블록만 건너뛴다(원본 스냅샷 구조 그대로).
    if os.environ.get("WAVE3_SNAPSHOT_CONSISTENCY_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            import combo_wave3_loops as _w3
            out["consistency"] = _w3.snapshot_consistency()
            if not dry_run:
                _write_out(OUT_JSON, json.dumps(out, ensure_ascii=False, indent=2))
        except Exception as e:  # noqa: BLE001
            out["consistency"] = {"ok": False, "error": str(e)[:120]}
    if (not dry_run) and _tl_on():
        try:
            _tl_finalize(out)
        except Exception as _tle:  # noqa: BLE001
            if isinstance(out.get("timeline"), dict):
                out["timeline"]["finalize_error"] = str(_tle)[:80]
    # 261230 TIME_AXIS_CANON_META_V1: 마지막 쓰기 뒤 canon_meta(produced_at·revision·sha256·freshness)를
    #   붙여 한 번 더 원자 기록한다. 롤백(1초): TIME_AXIS_CANON_META_V1=0 → 이 블록을 건너뛴다(옛 구조 그대로).
    if (not dry_run) and _ta_on():
        try:
            _ta_attach_meta(out, _ta_prev_meta)
            _write_out(OUT_JSON, json.dumps(out, ensure_ascii=False, indent=2))
        except Exception as _tae:  # noqa: BLE001
            out["timeaxis_meta_error"] = str(_tae)[:80]
    return out


# ---------- 270101 DIAG_SNAP_DEDUP_V1: 2분 크론 stdout(≈19KB JSON) 로그 비대 근본 차단 ----------
#   drive_box_0token_sync.sh 가 2분마다 이 스크립트를 불러 stdout 을 sync 로그에 붙인다(로그의 약 70%).
#   직전 출력과 '핵심 해시'가 같으면 1줄 요약만, 바뀌었을 때만 전체 JSON 을 찍는다.
#   핵심 해시 = 상태·판정 코어 + 섹션 구성(아래 DIAG_DEDUP_CORE_KEYS). mtime·timestamp·경과분
#   (elapsed/age)·부하(load/psi)처럼 매 회차 흔들리는 값은 넣지 않는다.
#   실측(12-29~31 sync 로그 189~509회): 본문 전체를 timestamp 제외해 비교하면 직전과 같은 회차가 0~11%뿐이라
#   로그가 거의 안 줄지만, 상태 코어는 94~95% 동일해 이 기준이면 실효 절감이 난다.
#   롤백(1초): DIAG_SNAP_DEDUP_V1=0 또는 ENV=0 → 예전처럼 매번 전체 JSON 출력(상태 파일도 안 씀).
DIAG_DEDUP_FLAG = "DIAG_SNAP_DEDUP_V1"
DIAG_DEDUP_STATE = STATE / "n100_diag_snapshot_stdout_dedup.json"
DIAG_DEDUP_CORE_KEYS = ("queue_counts_ok", "queue_counts_source", "recent_team_bus_15",
                        "bus_missing_from", "recent_team_bus_err", "consistency_ok",
                        "consistency_mismatches", "dry_run")
_DEDUP_ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:?\d{2})?")


def _diag_dedup_on() -> bool:
    if os.environ.get("ENV", "1") == "0":
        return False
    return os.environ.get(DIAG_DEDUP_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _diag_dedup_strip(o):
    """핵심 해시용 정규화 — 문자열 안의 ISO timestamp 는 <ts> 로 치환(mtime·timestamp 제외)."""
    if isinstance(o, str):
        return _DEDUP_ISO_RE.sub("<ts>", o)
    if isinstance(o, list):
        return [_diag_dedup_strip(x) for x in o]
    if isinstance(o, dict):
        return {k: _diag_dedup_strip(v) for k, v in o.items()}
    return o


def diag_snapshot_core_hash(payload: dict) -> str:
    """핵심 해시(16hex) — 상태·판정 코어 + 섹션 구성. mtime·timestamp·경과·부하 제외."""
    core = {k: payload.get(k) for k in DIAG_DEDUP_CORE_KEYS}
    core["sections"] = sorted(payload.keys())
    body = _diag_dedup_strip(core)
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def _diag_dedup_summary_line(payload: dict, core_sha: str, state: dict) -> str:
    """변동 없음일 때 찍는 1줄 요약(≈350B). 핵심 해시에 안 넣은 대표 수치는 여기 남긴다."""
    wrs = payload.get("wait_ready_split")
    short_wrs = ({k: wrs.get(k) for k in ("total", "ready_true_count", "runnable_count")}
                 if isinstance(wrs, dict) else None)
    summary = {
        "diag_snap_dedup": "unchanged",
        "core_sha": core_sha,
        "repeat": state.get("repeat", 0),
        "since": state.get("since"),
        "generated_at": payload.get("generated_at"),
        "in_progress_count": payload.get("in_progress_count"),
        "queue_counts_ok": payload.get("queue_counts_ok"),
        "wait_ready_split": short_wrs,
        "recent_team_bus_15": payload.get("recent_team_bus_15"),
        "bus_missing_from": payload.get("bus_missing_from"),
        "consistency_ok": payload.get("consistency_ok"),
        "dry_run": payload.get("dry_run"),
        "full_bytes": state.get("full_bytes"),
    }
    return json.dumps(summary, ensure_ascii=False, separators=(",", ":"))


def main() -> int:
    argv = sys.argv[1:]
    if "--timeaxis-state" in argv:
        # 261230 TIME_AXIS_CANON_META_V1: 정본 시간축 판정 0토큰 CLI — LIVE(→NOW)·STALE·UNKNOWN.
        #   예: python3 n100_diag_snapshot.py --timeaxis-state [--file <json>] [--now <epoch>]
        _tf = OUT_JSON
        if "--file" in argv:
            try:
                _tf = pathlib.Path(argv[argv.index("--file") + 1])
            except (IndexError, ValueError):
                pass
        _tn = None
        if "--now" in argv:
            try:
                _tn = float(argv[argv.index("--now") + 1])
            except (IndexError, ValueError):
                _tn = None
        try:
            _tdoc = json.loads(_tf.read_text(encoding="utf-8"))
        except Exception as _te:  # noqa: BLE001
            print(json.dumps({"state": "UNKNOWN", "display": "UNKNOWN", "reason": "read_failed:%s" % type(_te).__name__},
                             ensure_ascii=False))
            return 0
        print(json.dumps(timeaxis_state(_tdoc, now=_tn), ensure_ascii=False))
        return 0
    if "--weekly-diag" in argv:
        # 261230 §12.5①: 주간 자기 진단 3숫자 읽기 전용 실행(스냅샷 무수정 · 0토큰)
        _wd_days = 7
        try:
            if "--days" in argv:
                _wd_days = int(argv[argv.index("--days") + 1])
        except (ValueError, IndexError):
            _wd_days = 7
        _wd = build_weekly_self_diag(days=_wd_days)
        if "--json" in argv:
            print(json.dumps(_wd, ensure_ascii=False, indent=1))
        else:
            print("\n".join(_wd.get("display_lines") or []))
        return 0
    dry = "--dry-run" in argv
    out = build_snapshot(dry_run=dry)
    payload = {
        "generated_at": out.get("generated_at"),
        "in_progress_count": out.get("in_progress_count"),
        "queue_counts_ok": (out.get("queue_counts") or {}).get("ok"),
        "queue_counts_source": (out.get("queue_counts") or {}).get("source", "diag"),
        "wait_ready_split": ({k: (out.get("wait_ready_split") or {}).get(k)
                              for k in ("total", "ready_true_count", "ready_false_count", "runnable_count", "archived_count")}
                             if isinstance(out.get("wait_ready_split"), dict) and out["wait_ready_split"].get("ok") else None),
        "recent_team_bus_15": len(out.get("recent_team_bus_15", [])),
        "bus_missing_from": sum(1 for b in out.get("recent_team_bus_15", []) if b.get("from") == MISSING_FROM),
        "recent_team_bus_err": out.get("recent_team_bus_err", ""),
        "consistency_ok": (out.get("consistency") or {}).get("ok"),
        "consistency_mismatches": (out.get("consistency") or {}).get("mismatches", []),
        "dry_run": dry,
        "ops_8_indicators": out.get("ops_8_indicators"),
    }
    if out.get("throughput_delta") is not None:
        payload["throughput_delta"] = out.get("throughput_delta")
    if out.get("day_n_trend") is not None:
        payload["day_n_trend"] = out.get("day_n_trend")
    if out.get("codex_free_7d") is not None:
        payload["codex_free_7d"] = out.get("codex_free_7d")
    if out.get("boss_card_3line") is not None:
        payload["boss_card_3line"] = out.get("boss_card_3line")
    if out.get("nas_structure") is not None:
        payload["nas_structure"] = out.get("nas_structure")
    if out.get("valid_done_canon") is not None:
        payload["valid_done_canon"] = out.get("valid_done_canon")
    if out.get("user_slo_3") is not None:
        payload["user_slo_3"] = out.get("user_slo_3")
    if out.get("boss_card_canon4") is not None:
        payload["boss_card_canon4"] = out.get("boss_card_canon4")
    # 270101 DIAG_SNAP_DEDUP_V1: 직전 출력과 핵심 해시가 같으면 1줄 요약만(롤백: DIAG_SNAP_DEDUP_V1=0/ENV=0).
    line = None
    if _diag_dedup_on() and not dry:
        try:
            line = json.dumps(payload, ensure_ascii=False)
            core_sha = diag_snapshot_core_hash(payload)
            try:
                prev = json.loads(DIAG_DEDUP_STATE.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001 — 상태 파일 없음/깨짐 → 첫 회차처럼 전체 출력
                prev = {}
            now_iso = str(payload.get("generated_at") or time.strftime("%Y-%m-%dT%H:%M:%S%z"))
            if isinstance(prev, dict) and prev.get("core_sha") == core_sha:
                state = {"schema": "diag_snap_dedup_v1", "core_sha": core_sha,
                         "since": prev.get("since") or now_iso, "last_at": now_iso,
                         "repeat": int(prev.get("repeat") or 0) + 1,
                         "full_bytes": int(prev.get("full_bytes") or len(line))}
                _write_out(DIAG_DEDUP_STATE, json.dumps(state, ensure_ascii=False))
                print(_diag_dedup_summary_line(payload, core_sha, state))
                return 0
            state = {"schema": "diag_snap_dedup_v1", "core_sha": core_sha, "since": now_iso,
                     "last_at": now_iso, "repeat": 0, "full_bytes": len(line)}
            _write_out(DIAG_DEDUP_STATE, json.dumps(state, ensure_ascii=False))
        except Exception:  # noqa: BLE001 — 기록·해시 실패 시 예전처럼 전체 출력
            pass
    print(line if line is not None else json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
