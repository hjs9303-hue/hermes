#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""homev2_brief_snapshot.py — /home-v2/ 교번 5상태 브리핑 + 협업관제 요약 스냅샷 (0원·AI 0회).

매 2분 크론(또는 수동)으로 두 JSON을 대시보드 루트에 원자적으로 쓴다:
  · services/runtime/dashboard/homev2_shift_brief.json   — 교번 정본(shift_dia.db pat_offset+user_ov) 기반 오늘/어제/다음 근무
  · services/runtime/dashboard/homev2_ops_summary.json   — queue.db + work_core_runs 영수증 기준 실제 기록 vs 자체 보고

원칙
  · AI 호출 0회, 외부 호출 0회(127.0.0.1:8082 로컬 API만), 교번앱/큐/영수증 파일은 읽기 전용.
  · 채팅·버스 문구는 집계하지 않는다(채팅 보고 합산 금지 · 같은 티켓 ID 중복 제거).
  · 개인 이름·사번·DIA 번호는 JSON에 넣지 않는다.
  · 롤백(1초): HOMEV2_SHIFT_BRIEF_V1=0 → enabled:false 로 덮어써 화면 신규 블록 숨김.
      HOMEV2_SHIFT_BRIEF_V1=0 python3 homev2_brief_snapshot.py --write
  · 261229-DAY3A-BIG3: Redis(:6379) 대장 부품 1차 활용 — agents.items[].alive(생존 true/false) + redis_bus.seq(hermes:bus:seq).
      읽기 전용(쓰기 0) · 롤백(1초): REDIS_BUS_STATUS_V1=0 → 이 두 필드를 안 붙임(이전 출력과 동일).
  · 사용법: homev2_brief_snapshot.py [--write|--dry] [--now 2026-12-29T10:00:00+09:00]
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

_SCRIPT_HERMES = Path(__file__).resolve().parent.parent
HOME = Path.home()
HERMES = Path(
    os.environ.get("HERMES_HOME")
    or (str(_SCRIPT_HERMES) if (_SCRIPT_HERMES / "services" / "runtime" / "dashboard").is_dir() else str(HOME / ".hermes"))
)
DASH = Path(os.environ.get("HOMEV2_DASH") or str(HERMES / "services" / "runtime" / "dashboard"))
SCRIPTS = _SCRIPT_HERMES / "scripts" if (_SCRIPT_HERMES / "scripts").is_dir() else (HERMES / "scripts")
STATE_DIR = Path(os.environ.get("HOMEV2_STATE_DIR") or str(HERMES / "state"))
SHIFT_DB = DASH / "shift_dia.db"
SHIFT_DATA = DASH / "shift_data.json"
QUEUE_DB = STATE_DIR / "queue.db"
RUNS_DIR = STATE_DIR / "work_core_runs"
BASELINE_PATH = STATE_DIR / "homev2_ops_baseline.json"
STATE_PATH = STATE_DIR / "homev2_shift_brief.json"
RUNS_CACHE_PATH = STATE_DIR / "homev2_runs_cache.json"   # HB_RUNS_CACHE_V1: work_core_runs 영수증 지문 캐시
OUT_SHIFT = DASH / "homev2_shift_brief.json"
OUT_OPS = DASH / "homev2_ops_summary.json"
ZERO_LIFE_COMBO = Path(
    os.environ.get("HOMEV2_LIFE_COMBO_MD")
    or str(HERMES / "data" / "zero_reports" / "00_아침_생활합본_최신.md")
)
LIFEAPP_LINK_FLAG = "LIFEAPP_LINK_V1"
LIFEAPP_BRIEF_MD_FLAG = "LIFEAPP_LINK_BRIEF_MD_V1"
ALLOWED_STUDY_SUBJECTS = ("기계", "법령", "NCS", "면접")
_FORBIDDEN_CLAIM_RE = re.compile(
    r"(의학적\s*(진단|처방|소견)|재활\s*처방|승무\s*(적합|부적합|가능|불가)|운전\s*(적합|부적합|가능|불가))"
)
LOCAL_API = "http://127.0.0.1:8082"
KST = dt.timezone(dt.timedelta(hours=9))
FLAG = "HOMEV2_SHIFT_BRIEF_V1"
EMP = "115740"          # 이지우 님 사번 — JSON 출력에는 절대 넣지 않음(조회 키로만)
OFFICE = "gwangan"
SCHEMA_SHIFT = "homev2.shift_brief.v1"
SCHEMA_OPS = "homev2.ops_summary.v1"
STALE_AFTER_H = 24

PROJECTS = ["독서", "음악", "교번", "투자", "공부", "대시보드", "공통"]
PROJECT_RULES = [
    ("독서", ("독서", "하루서재", "서재", "reading", "haru", "도서", "책")),
    ("음악", ("음악", "뮤직", "musewave", "music", "가사", "플레이어", "오디오", "audio")),
    ("교번", ("교번", "shift", "근무표", "다이아", "기관사")),
    ("투자", ("투자", "invest", "종목", "차트", "백테스트", "텔레그램", "주식", "매매", "타점", "시황")),
    ("공부", ("공부", "study", "시험", "법령", "기계", "ncs", "교재", "ox", "문제")),
    ("대시보드", ("대시보드", "dashboard", "home-v2", "homev2", "관제", "브리프", "brief", "ui_dynamic", "화면", "디자인")),
]


def _flag_on() -> bool:
    return str(os.environ.get(FLAG, "1")).strip().lower() not in ("0", "false", "off", "no")


def _atomic_write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def _runs_cache_on() -> bool:
    """HB_RUNS_CACHE_V1: 기본 ON, =0 이면 run_*.json 캐시를 읽지도 쓰지도 않는다(기존 동작 100% 동일)."""
    return str(os.environ.get("HB_RUNS_CACHE_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _load_runs_cache() -> dict:
    try:
        obj = json.loads(RUNS_CACHE_PATH.read_text(encoding="utf-8"))
        ent = obj.get("entries") if isinstance(obj, dict) else None
        return ent if isinstance(ent, dict) else {}
    except Exception:
        return {}


def _save_runs_cache(entries: dict) -> None:
    try:
        _atomic_write(RUNS_CACHE_PATH, {"v": 1, "entries": entries})
    except Exception:
        pass


def _now() -> dt.datetime:
    return dt.datetime.now(KST)


def _iso(d: dt.datetime) -> str:
    return d.astimezone(KST).isoformat(timespec="seconds")


def _load_shift_module():
    """교번 정본 계산 함수 재사용 (shift_morning_brief.py — 기존 정본, 새 계산기 0)."""
    p = SCRIPTS / "shift_morning_brief.py"
    spec = importlib.util.spec_from_file_location("shift_morning_brief_ssot", str(p))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # main() 은 __name__ 가드라 실행되지 않음
    # 격리 테스트·커스텀 DASH 환경에서도 정본 DB/JSON 경로를 일관되게 사용
    mod.DASH = str(DASH)
    mod.SHIFT_DB = str(SHIFT_DB)
    mod.SHIFT_DATA = str(SHIFT_DATA)
    core_js = DASH / "shift_src" / "modules" / "00-core.js"
    if core_js.is_file():
        mod.CORE_JS = str(core_js)
    return mod


def build_shift_brief(now: dt.datetime) -> dict:
    out = {
        "schema": SCHEMA_SHIFT,
        "flag": FLAG,
        "enabled": True,
        "generated_at": _iso(now),
        "source": "shift_dia.db(pat_offset+user_ov) + shift_data.json + DIA_T",
        "source_ok": False,
        "source_error": "",
        "office": OFFICE,
        "anchor_date": now.date().isoformat(),
        "stale_after_hours": STALE_AFTER_H,
        "ov_count": 0,
        "days": {},
        "prev": None,
        "today": None,
        "next_work": None,
    }
    try:
        mod = _load_shift_module()
        data = json.loads(Path(SHIFT_DATA).read_text(encoding="utf-8"))
        dia_t = mod.load_dia_t()
        hols = mod.load_hols()
        if not isinstance(data, dict) or not data.get(OFFICE):
            raise ValueError("교번 자료가 비었어요")
        if not dia_t:
            raise ValueError("다이아 시간표(DIA_T)를 읽지 못했어요")
        if not hols:
            raise ValueError("공휴일 표를 읽지 못했어요")
        pat_offset, user_office, ov_map = mod.load_user_and_ov(data, EMP)
        office = OFFICE
        po = pat_offset if office == user_office else 0
        today = now.date()
        days = {}
        # 어제~+14일: 5상태 판정(어제 야간 연장) + 다음 근무 + 시뮬레이션에 충분한 범위
        for i in range(-1, 15):
            d = today + dt.timedelta(days=i)
            rec = mod.build_day(data, dia_t, office, d, hols, pat_offset=po, ov_map=ov_map)
            if not rec:
                continue
            ds = d.isoformat()
            src = "user_ov" if ds in (ov_map or {}) else ("plan2027" if ds.startswith("2027-") else "pattern")
            days[ds] = {
                "date": ds,
                "dow": rec.get("dow"),
                "type": rec.get("type"),
                "badge": rec.get("badge"),
                "type_label": rec.get("label"),
                "start": rec.get("start") or None,
                "end": rec.get("end") or None,
                "leave_home": rec.get("leave_home") or None,
                "home": rec.get("home") or None,
                "gwangan_exit_min": rec.get("gwangan_exit_min") or None,
                "note": rec.get("note") or "",
                "src": src,
            }
        out["days"] = days
        out["ov_count"] = len(ov_map or {})
        out["prev"] = days.get((today - dt.timedelta(days=1)).isoformat())
        out["today"] = days.get(today.isoformat())
        nw = None
        for i in range(1, 15):
            d = today + dt.timedelta(days=i)
            e = days.get(d.isoformat())
            if e and e.get("type") in ("day", "night"):
                nw = {k: e.get(k) for k in ("date", "dow", "type", "badge", "type_label", "start", "end", "leave_home")}
                break
        out["next_work"] = nw
        if not out["today"]:
            raise ValueError("오늘 교번이 자료 범위에 없어요")
        out["source_ok"] = True
    except Exception as exc:  # noqa: BLE001
        out["source_ok"] = False
        out["source_error"] = str(exc)[:160]
    return out


# ───────────────────────────── 협업관제 요약 ─────────────────────────────
def _api_json(path: str, timeout: float = 4.0):
    try:
        req = urllib.request.Request(LOCAL_API + path)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


CORE_ACTIONS_FLAG = "HOMEV2_CORE_ACTIONS_V1"   # 롤백(1초): =0 → core_actions 필드를 안 붙임(이전 출력과 동일함)


def _core_actions_on() -> bool:
    return str(os.environ.get(CORE_ACTIONS_FLAG, "1")).strip().lower() not in ("0", "false", "off", "no")


def _core_actions_probe(now: dt.datetime) -> dict:
    """261229-ROUND4-3: 실사용 핵심 행동 3개(공부·음악·투자) 정상/실패 1줄 — 로컬 GET만(쓰기 0·AI 0).
    공부=/api/study/progress · 음악=/music-app/api/chart · 투자=/api/investment/radar.
    실패 조건: 응답 없음·ok 아님·목록 0개. 투자는 시세 ts가 3시간 넘으면 오래됨(stale)."""
    items = {}
    # (a) 공부방: 진도 API가 응답하고 오늘 푼 문제 수를 읽을 수 있으면 정상
    st = _api_json("/api/study/progress", timeout=2.0)
    ok_s = bool(isinstance(st, dict) and st.get("ok") is True and (st.get("volumes") or []))
    solved = ((st or {}).get("today") or {}).get("solved") if ok_s else None
    items["study"] = {"ok": ok_s, "state": "ok" if ok_s else "fail", "detail": ("오늘 %s문제" % solved) if ok_s else "진도 응답 없음"}
    # (b) 음악: 차트가 응답하고 곡이 1개 이상이면 정상 · 차트 날짜가 2일 넘게 오래되면 stale
    ch = _api_json("/music-app/api/chart", timeout=2.0)
    n_m = len(ch.get("items") or []) if isinstance(ch, dict) else 0
    ok_m = bool(isinstance(ch, dict) and ch.get("ok") is True and n_m > 0)
    stale_m = False
    try:
        if ok_m and ch.get("date"):
            cdate = dt.datetime.strptime(str(ch.get("date")), "%Y%m%d").date()
            stale_m = (now.date() - cdate).days > 2
    except Exception:
        pass
    items["music"] = {"ok": ok_m and not stale_m, "stale": stale_m,
                      "state": ("ok" if not stale_m else "stale") if ok_m else "fail",
                      "detail": ("차트 %d곡 · %s" % (n_m, ch.get("date"))) if ok_m else "차트 응답 없음"}
    # (c) 투자: 시세 요약이 응답하고 종목이 1개 이상 + 시세 갱신 3시간 이내면 정상
    rd = _api_json("/api/investment/radar", timeout=2.0)
    n_i = len(rd.get("items") or []) if isinstance(rd, dict) else 0
    ok_i = bool(isinstance(rd, dict) and rd.get("ok") is True and n_i > 0)
    stale_i = False
    age_min = None
    try:
        if ok_i and rd.get("ts"):
            t_ts = dt.datetime.strptime(str(rd.get("ts")), "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)
            age_min = int((now - t_ts).total_seconds() // 60)
            stale_i = age_min > 180
    except Exception:
        pass
    items["invest"] = {"ok": ok_i and not stale_i, "stale": stale_i, "age_min": age_min,
                       "state": ("ok" if not stale_i else "stale") if ok_i else "fail",
                       "detail": (("시세 %d종목 · %s분 전" % (n_i, age_min)) if age_min is not None else ("시세 %d종목" % n_i)) if ok_i else "시세 응답 없음"}
    names = {"study": "공부", "music": "음악", "invest": "투자"}
    ok_count = sum(1 for k in ("study", "music", "invest") if items[k]["ok"])
    bad = []
    for k in ("study", "music", "invest"):
        if not items[k]["ok"]:
            why = "오래됨" if items[k].get("stale") else "응답 없음"
            bad.append("%s(%s)" % (names[k], why))
    if ok_count == 3:
        line = "핵심 3행동 정상 3/3 — 공부·음악·투자"
    else:
        line = "핵심 3행동 정상 %d/3 — %s" % (ok_count, " · ".join(bad))
    return {"line": line, "ok_count": ok_count, "total": 3, "flag": CORE_ACTIONS_FLAG, "items": items}


def _classify_project(text: str) -> str:
    t = str(text or "").lower()
    for name, keys in PROJECT_RULES:
        for k in keys:
            if k in t:
                return name
    return "공통"


def _short(s: str, n: int = 44) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _team_map():
    out = {}
    try:
        reg = json.loads((HERMES / "registry" / "teams.json").read_text(encoding="utf-8"))
        for team, members in (reg.get("teams") or {}).items():
            for m in members or []:
                out[str(m)] = team
    except Exception:
        pass
    return out


def _redis_bus_status():
    """261229-DAY3A-BIG3: Redis(:6379) 1차 활용 — hermes:bus:seq 읽기 + live_redis_bus.list_alive_workers() 생존 조회(읽기 전용).
    롤백(1초): REDIS_BUS_STATUS_V1=0 → None(이전 출력과 100% 동일). Redis 장애·미기동은 error 문자열로만 남긴다."""
    if str(os.environ.get("REDIS_BUS_STATUS_V1", "1")).strip().lower() in ("0", "false", "off", "no"):
        return None
    out = {"seq": None, "alive_workers": [], "error": ""}
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import live_redis_bus as _lrb
        raw = _lrb._resp_cmd("GET", "hermes:bus:seq")
        if raw is not None and str(raw).strip() != "":
            try:
                out["seq"] = int(raw)
            except (TypeError, ValueError):
                out["seq"] = str(raw)[:40]
        for w in _lrb.list_alive_workers() or []:
            if isinstance(w, dict):
                out["alive_workers"].append({
                    "worker": str(w.get("worker") or "")[:60],
                    "ticket": str(w.get("ticket") or "-")[:40],
                    "state": str(w.get("state") or "")[:30],
                    "ts": w.get("ts"),
                })
    except Exception as exc:  # noqa: BLE001
        out["error"] = str(exc)[:120]
    return out


def build_ops_summary(now: dt.datetime) -> dict:
    now_ts = now.timestamp()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_start_ts = day_start.timestamp()
    yday = (now.date() - dt.timedelta(days=1)).isoformat()
    today_s = now.date().isoformat()
    out = {
        "schema": SCHEMA_OPS,
        "flag": FLAG,
        "enabled": True,
        "generated_at": _iso(now),
        "source_ok": False,
        "source_error": "",
        "basis": "queue.db + work_core_runs 영수증 · 채팅·버스 문구 제외 · 티켓 ID 중복 제거",
        "actual": {},
        "self_report": {},
        "agents": {"counts": {}, "items": []},
        "projects": [],
        "timeline": [],
        "yesterday": None,
    }
    if _core_actions_on():
        try:
            out["core_actions"] = _core_actions_probe(now)
        except Exception as exc:  # noqa: BLE001
            out["core_actions"] = {"line": "핵심 3행동 확인 실패 — " + str(exc)[:80], "ok_count": 0, "total": 3, "items": {}}
    qs = _api_json("/api/queue-stats")
    ws = _api_json("/api/worker-status")
    counts = {}
    open_rows = []
    today_done_ids = []
    titles = {}
    try:
        con = sqlite3.connect("file:%s?mode=ro" % str(QUEUE_DB), uri=True, timeout=3.0)
        con.row_factory = sqlite3.Row
        for r in con.execute("SELECT status, COUNT(*) AS n FROM tickets GROUP BY status").fetchall():
            counts[str(r["status"])] = int(r["n"])
        for r in con.execute(
            "SELECT id, title, status, priority, stage, claimed_by, owner FROM tickets WHERE status IN ('대기','진행중','보류')"
        ).fetchall():
            open_rows.append(dict(r))
        for r in con.execute("SELECT id, title FROM tickets WHERE status='완료' ORDER BY updated_at DESC LIMIT 400").fetchall():
            titles[str(r["id"])] = str(r["title"] or "")
        for r in open_rows:
            titles[str(r.get("id") or "")] = str(r.get("title") or "")
        rows = con.execute(
            "SELECT ts, ticket_id FROM events WHERE kind='transition' AND detail LIKE '완료 %' AND ts>=? ORDER BY ts",
            (day_start_ts,),
        ).fetchall()
        seen = set()
        for r in rows:
            tid = str(r["ticket_id"] or "")
            if tid and tid not in seen:
                seen.add(tid)
                today_done_ids.append(tid)
        con.close()
    except Exception as exc:  # noqa: BLE001
        out["source_error"] = ("queue.db 읽기 실패: " + str(exc))[:160]

    # ── work_core_runs 영수증 (실제 기록) ──
    # HB_RUNS_CACHE_V1(기본 ON): run_*.json 을 (mtime_ns, size) 지문 캐시(state/homev2_runs_cache.json)로
    #   바뀐 파일만 다시 파싱한다. 캐시 항목 = [mtime_ns, size, ticket, rc, vok, status, worker].
    #   =0 이면 캐시를 읽지도 쓰지도 않아 예전과 100% 같다. 캐시 손상·쓰기 실패는 조용히 원래 파싱으로 fallback.
    rec_24 = []      # (mtime, ticket, rc, verify_ok, status, worker)
    verified_ts = {}
    cache_on = _runs_cache_on()
    cache_old = _load_runs_cache() if cache_on else {}
    cache_new = {}
    try:
        for fp in glob.glob(str(RUNS_DIR / "run_*.json")):
            try:
                stt = os.stat(fp)
                mt = stt.st_mtime
            except OSError:
                continue
            if mt < now_ts - 36 * 3600:
                continue
            row = None
            ce = None
            if cache_on:
                ce = cache_old.get(fp)
                if (isinstance(ce, list) and len(ce) == 7 and ce[0] == int(stt.st_mtime_ns)
                        and ce[1] == int(stt.st_size)):
                    row = ce[2:]
            if row is None:
                try:
                    d = json.loads(Path(fp).read_text(encoding="utf-8"))
                except Exception:
                    continue
                rc = d.get("rc")
                row = [str(d.get("ticket") or ""), rc,
                       bool((d.get("verify") or {}).get("ok") is True and rc == 0),
                       str(d.get("status") or ""), str(d.get("worker") or "")]
                if cache_on:
                    ce = [int(stt.st_mtime_ns), int(stt.st_size)] + row
            if cache_on:
                cache_new[fp] = ce
            ticket, rc, vok, status, worker = row
            if not ticket:
                continue
            rec_24.append((mt, ticket, rc, vok, status, worker))
            if vok and mt >= now_ts - 24 * 3600:
                verified_ts[ticket] = max(verified_ts.get(ticket, 0), mt)
    except Exception:
        pass
    if cache_on and cache_new != cache_old:
        _save_runs_cache(cache_new)
    rec24 = [r for r in rec_24 if r[0] >= now_ts - 24 * 3600]
    done_verified = [t for t in today_done_ids if t in verified_ts]
    done_unverified = [t for t in today_done_ids if t not in verified_ts]

    tickets = (qs or {}).get("tickets") or {}
    actual = {
        "done_today": len(today_done_ids),
        "done_today_verified": len(done_verified),
        "done_today_unverified": len(done_unverified),
        "in_progress": tickets.get("in_progress", counts.get("진행중")),
        "waiting": tickets.get("waiting", counts.get("대기")),
        "held": tickets.get("held", counts.get("보류")),
        "blocked": tickets.get("blocked"),
        "decision": tickets.get("decision"),
        "done_total": tickets.get("done", counts.get("완료")),
        "done_yesterday": tickets.get("done_yesterday"),
        "done_delta": tickets.get("done_delta"),
        "blocked_delta": tickets.get("blocked_delta"),
        "decision_delta": tickets.get("decision_delta"),
        "verified_24h_tickets": len(verified_ts),
        "receipts_24h": len(rec24),
        "receipts_24h_ok": len([r for r in rec24 if r[3]]),
        "source_queue_db": bool(counts),
        "source_queue_stats": bool(tickets),
    }
    out["actual"] = actual

    # ── 자체 보고(검증 증거 없음) — worker-status lifecycle 요약 ──
    ws_sum = (ws or {}).get("summary") or {}
    life = ws_sum.get("tickets") or {}
    out["self_report"] = {
        "reported_unverified_total": life.get("reported"),
        "final_done_total": life.get("final_done"),
        "today_without_receipt": len(done_unverified),
        "chat_reports_counted": 0,
        "basis": "worker-status lifecycle(완료보고=검증 증거 없음) + 오늘 완료 전환 ∩ 영수증 대조",
    }

    # ── 에이전트 카드 (쉬는 중 vs 고장남 구분) ──
    tmap = _team_map()
    workers = (ws or {}).get("workers") or []
    a_counts = {"working": 0, "broken": 0, "limit": 0, "resting": 0}
    a_items = []
    for w in workers:
        st_kr = str(w.get("state_kr") or w.get("state") or "")
        detail = str(w.get("detail") or "")
        working = bool(w.get("working"))
        low = (st_kr + " " + detail)
        if working:
            cls = "working"
        elif ("휴먼" in st_kr) or ("한도" in low):
            cls = "limit"
        elif ("의심" in st_kr) or ("기록 없음" in st_kr) or ("응답" in low) or ("오류" in low):
            cls = "broken"
        else:
            cls = "resting"
        a_counts[cls] += 1
        recent = w.get("recent") or []
        last_result = ""
        if w.get("recent_done_at"):
            last_result = str(w.get("recent_done_at"))
        elif recent and isinstance(recent[0], dict):
            last_result = str(recent[0].get("id") or "") + " " + str(recent[0].get("title") or "")
        a_items.append({
            "id": str(w.get("worker") or ""),
            "name": str(w.get("name") or w.get("worker") or ""),
            "team": tmap.get(str(w.get("worker") or ""), ""),
            "cls": cls,
            "state": st_kr,
            "ticket": str(w.get("ticket") or ""),
            "ticket_title": _short(w.get("ticket_title") or "", 46),
            "last_result": _short(last_result, 46),
            "reason": _short(detail, 92),
            "last_activity": str(w.get("last_activity_kr") or ""),
        })
    order = {"working": 0, "broken": 1, "limit": 2, "resting": 3}
    a_items.sort(key=lambda x: (order.get(x["cls"], 9), x["id"]))
    # ── 261229-DAY3A-BIG3: Redis 대장 부품 1차 활용 — hermes:bus:seq + list_alive_workers() 생존(읽기만, 쓰기 0) ──
    rb = _redis_bus_status()
    if rb is not None:
        alive_ids = {str(w.get("worker") or "") for w in rb.get("alive_workers") or []}
        for it in a_items:
            it["alive"] = it.get("id") in alive_ids
        a_counts["alive"] = sum(1 for it in a_items if it.get("alive"))
        out["redis_bus"] = {
            "seq": rb.get("seq"),
            "alive": bool(alive_ids),
            "alive_count": len(alive_ids),
            "workers": rb.get("alive_workers") or [],
            "source": "redis hermes:bus:seq + live_redis_bus.list_alive_workers()",
        }
        if rb.get("error"):
            out["redis_bus"]["error"] = rb["error"]
    out["agents"] = {
        "counts": {**a_counts, "total": len(a_items), "source": "worker-status(/api/worker-status)" if workers else ""},
        "items": a_items,
    }

    # ── 프로젝트별 진행판 (열린 티켓 제목 키워드 기준) ──
    pj = {name: {"name": name, "doing": 0, "waiting": 0, "blocked": 0, "done_today": 0} for name in PROJECTS}
    for r in open_rows:
        name = _classify_project(str(r.get("title") or "") + " " + str(r.get("id") or ""))
        st = str(r.get("status") or "")
        if st == "진행중":
            pj[name]["doing"] += 1
        elif st == "대기":
            pj[name]["waiting"] += 1
        elif st == "보류":
            pj[name]["blocked"] += 1
    for tid in today_done_ids:
        tb = titles.get(tid) or ""
        if not tb:
            # 제목을 못 찾으면 이벤트 상세의 파일명으로 대략 분류
            tb = tid
        name = _classify_project(str(tb) + " " + tid)
        pj[name]["done_today"] += 1
    out["projects"] = [pj[n] for n in PROJECTS]

    # ── 핵심 사건 타임라인 (채팅 원문 없이 상태 전환 + 영수증만) ──
    timeline = []
    try:
        con = sqlite3.connect("file:%s?mode=ro" % str(QUEUE_DB), uri=True, timeout=3.0)
        ev = con.execute(
            "SELECT ts, kind, ticket_id, detail FROM events WHERE ts>=? AND ticket_id<>'' ORDER BY seq",
            (now_ts - 12 * 3600,),
        ).fetchall()
        by_t = {}
        order_t = []
        for ts, kind, tid, detail in ev:
            tid = str(tid or "")
            if not tid:
                continue
            if tid not in by_t:
                by_t[tid] = []
                order_t.append(tid)
            by_t[tid].append((float(ts), str(kind or ""), str(detail or "")))
        # 오늘 완료 → 진행중 → 최근 순으로 티켓 5개
        active_ids = [str(r["id"]) for r in open_rows if r.get("status") == "진행중"]
        pick = []
        for tid in today_done_ids + active_ids + list(reversed(order_t)):
            if tid not in pick and tid in by_t:
                pick.append(tid)
            if len(pick) >= 5:
                break
        # 제목이 최근 400건 밖이면 그 티켓만 콕 집어 보완
        for tid in pick:
            if not titles.get(tid):
                try:
                    rr = con.execute("SELECT title FROM tickets WHERE id=? LIMIT 1", (tid,)).fetchone()
                    if rr:
                        titles[tid] = str(rr[0] or "")
                except Exception:
                    pass
        con.close()
        for tid in pick:
            prev_status = ""
            doing_seen = 0
            last_stage_ts = 0.0
            stages = []
            for ts, kind, detail in by_t[tid]:
                st = detail.split(" ")[0] if detail else ""
                if kind == "transition":
                    if st == "대기" and not stages:
                        stages.append((ts, "요청"))
                    elif st == "진행중":
                        doing_seen += 1
                        if doing_seen == 1:
                            stages.append((ts, "착수"))
                        elif ts - last_stage_ts > 90 and not any(s[1] == "재개" for s in stages):
                            stages.append((ts, "재개"))
                        last_stage_ts = ts
                    elif st == "보류":
                        stages.append((ts, "보류"))
                    elif st == "완료":
                        stages.append((ts, "완료"))
                prev_status = st
            # 영수증 검증 단계
            vt = verified_ts.get(tid)
            if vt:
                stages.append((vt, "검증"))
            stages.sort(key=lambda x: x[0])
            # 너무 잦은 중복은 단계명 기준 1회로 접는다
            seen_stage = set()
            for ts, stage in stages:
                if stage in ("요청", "착수", "재개", "보류", "검증", "완료"):
                    key = (tid, stage)
                    if key in seen_stage:
                        continue
                    seen_stage.add(key)
                d = dt.datetime.fromtimestamp(ts, KST)
                timeline.append({
                    "ts": d.isoformat(timespec="seconds"),
                    "hm": d.strftime("%H:%M"),
                    "ticket": tid,
                    "title": _short(titles.get(tid) or tid, 40),
                    "stage": stage,
                })
        timeline.sort(key=lambda x: x["ts"])
        timeline = timeline[-12:]
    except Exception:
        timeline = []
    out["timeline"] = timeline

    # ── 어제 기준선(선택) ──
    try:
        base = json.loads(BASELINE_PATH.read_text(encoding="utf-8")) if BASELINE_PATH.exists() else {}
        days_b = base.get("days") if isinstance(base.get("days"), dict) else {}
        out["yesterday"] = days_b.get(yday)
        days_b[today_s] = {
            "captured_at": _iso(now),
            "in_progress": actual.get("in_progress"),
            "waiting": actual.get("waiting"),
            "blocked": actual.get("blocked"),
            "decision": actual.get("decision"),
            "done_total": actual.get("done_total"),
        }
        for k in sorted(days_b.keys())[:-7]:
            days_b.pop(k, None)
        _atomic_write(BASELINE_PATH, {"schema": "homev2.ops_baseline.v1", "updated_at": _iso(now), "days": days_b})
    except Exception:
        pass

    out["source_ok"] = bool(actual.get("source_queue_db") or actual.get("source_queue_stats"))
    return out


# ───────────────────────────── 생활앱 4경로 실데이터 연동 (270101-IMPL3-LIFEAPP-LINK) ─────────────────────────────
def _life_link_on() -> bool:
    return str(os.environ.get(LIFEAPP_LINK_FLAG, "1")).strip().lower() not in ("0", "false", "off", "no")


def _life_brief_md_on() -> bool:
    return str(os.environ.get(LIFEAPP_BRIEF_MD_FLAG, "1")).strip().lower() not in ("0", "false", "off", "no")


def _sha_obj(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _parse_hhmm_min(val) -> int | None:
    if not val:
        return None
    s = str(val).strip()
    next_day = "(+1)" in s
    m = re.match(r"^(\d{1,2}):(\d{2})", s)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if not (0 <= h <= 23 and 0 <= mi <= 59):
        return None
    return h * 60 + mi + (1440 if next_day else 0)


def _fmt_hhmm_min(mins: int) -> str:
    m = int(mins) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def _read_json_safe(path: Path, default=None):
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _load_shift_rev(db_path: Path, emp: str = EMP) -> int:
    if not db_path.is_file():
        return 0
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        try:
            row = con.execute("SELECT rev FROM shift_rev WHERE emp=?", (str(emp),)).fetchone()
            return int(row[0]) if row and row[0] is not None else 0
        finally:
            con.close()
    except Exception:
        return 0


def _load_user_prefs() -> dict:
    p = Path(os.environ.get("LIFEAPP_USER_PREFS") or str(STATE_DIR / "life_user_prefs.json"))
    raw = _read_json_safe(p, {})
    return raw if isinstance(raw, dict) else {}


def _load_life_items_ro(today_s: str) -> list[dict]:
    """life_items.db(mode=ro) 우선, 없으면 data/life_items.json(읽기 전용)에서 미완료 일정·마감을 읽는다."""
    dbp = DASH / "life_items.db"
    items: list[dict] = []
    if dbp.is_file():
        try:
            con = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=5)
            con.row_factory = sqlite3.Row
            try:
                rows = con.execute("SELECT * FROM life_items WHERE COALESCE(done,0)=0 ORDER BY date, created").fetchall()
                for r in rows:
                    items.append({k: r[k] for k in r.keys() if r[k] is not None})
            finally:
                con.close()
        except Exception:
            items = []
    if not items:
        raw = _read_json_safe(DASH / "data" / "life_items.json", {})
        if isinstance(raw, dict) and isinstance(raw.get("items"), list):
            items = [it for it in raw["items"] if isinstance(it, dict) and not it.get("done")]
    today_d = dt.date.fromisoformat(today_s)
    out = []
    for it in items:
        ds = str(it.get("date") or "").strip()[:10]
        if not ds:
            continue
        try:
            d = dt.date.fromisoformat(ds)
        except ValueError:
            continue
        diff = (d - today_d).days
        if diff < 0 or diff > 3:
            continue
        # note/title에 HH:MM-HH:MM 또는 HH:MM~HH:MM 구간이 있으면 비충돌 차단 구간으로 인식
        txt = f"{it.get('title') or ''} {it.get('note') or ''}"
        tm = re.search(r"(\d{1,2}:\d{2})\s*[-~]\s*(\d{1,2}:\d{2})", txt)
        s_min = _parse_hhmm_min(tm.group(1)) if tm else None
        e_min = _parse_hhmm_min(tm.group(2)) if tm else None
        if s_min is not None and e_min is not None and e_min <= s_min:
            s_min, e_min = None, None
        out.append({
            "id": str(it.get("id") or ""),
            "tab": str(it.get("tab") or "family"),
            "title": str(it.get("title") or "생활 일정")[:60],
            "date": ds,
            "days_left": diff,
            "start_min": s_min if diff == 0 else None,
            "end_min": e_min if diff == 0 else None,
            "source": "life_items.db",
        })
    return out


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    clean = sorted((max(0, int(s)), min(1440, int(e))) for s, e in intervals if int(e) > int(s))
    if not clean:
        return []
    merged = [clean[0]]
    for s, e in clean[1:]:
        ps, pe = merged[-1]
        if s <= pe:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def _subtract_intervals(base: list[tuple[int, int]], busy: list[tuple[int, int]]) -> list[tuple[int, int]]:
    res = list(base)
    for bs, be in _merge_intervals(busy):
        nxt = []
        for s, e in res:
            if be <= s or bs >= e:
                nxt.append((s, e))
            else:
                if s < bs:
                    nxt.append((s, bs))
                if be < e:
                    nxt.append((be, e))
        res = nxt
    return [(s, e) for s, e in res if e - s >= 15]


def _compute_availability(shift_brief: dict, life_events: list[dict], prefs: dict, now: dt.datetime) -> dict:
    """교번 정본 시각(하드코딩 0)과 생활·사용자 고정 일정을 빼고 가용시간 슬롯을 계산한다."""
    today = shift_brief.get("today") or {}
    prev = shift_brief.get("prev") or {}
    st = str(today.get("type") or "unknown")
    wake = _parse_hhmm_min(prefs.get("wake_hhmm"))
    sleep = _parse_hhmm_min(prefs.get("sleep_hhmm"))
    wake = 420 if wake is None else max(0, min(720, wake))        # 사용자 활동 창 시작(출퇴근 시각 아님)
    sleep = 1380 if sleep is None else max(wake + 120, min(1440, sleep))

    busy: list[dict] = []
    # 1) 어제 야간 근무가 자정을 넘어 오늘 아침까지 이어지는 구속 구간 (정본 prev.end 기준)
    if prev.get("type") == "night":
        pe = _parse_hhmm_min(prev.get("end"))
        if pe is not None and pe < 1440:
            busy.append({"start_min": 0, "end_min": pe, "kind": "prev_night_shift", "label": f"어제 야간 연장(~{prev.get('end')})"})

    # 2) 오늘 교번 정본 구속 구간 (leave_home/start ~ home/gwangan_exit_min/end — 출퇴근 시각 하드코딩 0)
    work_s = _parse_hhmm_min(today.get("leave_home")) or _parse_hhmm_min(today.get("start"))
    work_e = _parse_hhmm_min(today.get("home")) or _parse_hhmm_min(today.get("gwangan_exit_min")) or _parse_hhmm_min(today.get("end"))
    if st in ("day", "d1") and work_s is not None and work_e is not None:
        busy.append({
            "start_min": work_s,
            "end_min": min(1440, work_e),
            "kind": "shift_work",
            "label": f"교번 근무·이동({_fmt_hhmm_min(work_s)}~{_fmt_hhmm_min(min(1440, work_e))})",
        })
    elif st == "night" and work_s is not None:
        # 야간 출근 전 40분 출발·정비 여유(shift_commute_rules.v1.json constants.work_start_after_clock_in_min 참조)
        busy.append({
            "start_min": work_s,
            "end_min": 1440,
            "kind": "shift_night",
            "label": f"야간 근무·출근({_fmt_hhmm_min(work_s)}~)",
        })
    elif st == "rest":
        # 야간 직후 비번: 종료 시각까지 구속 + 회복 수면 보호(종료 후 360분=6시간 우선 확보)
        re_end = _parse_hhmm_min(today.get("end")) or _parse_hhmm_min(prev.get("end"))
        if re_end is not None and re_end < 1440:
            busy.append({"start_min": 0, "end_min": re_end, "kind": "post_night_end", "label": f"야간 종료(~{_fmt_hhmm_min(re_end)})"})
            rec_end = min(sleep, re_end + 360)
            busy.append({"start_min": re_end, "end_min": rec_end, "kind": "recovery_rest", "label": f"비번 수면·회복 우선({_fmt_hhmm_min(re_end)}~{_fmt_hhmm_min(rec_end)})"})

    # 3) 생활 일정(life_items.db) 시간 구간
    for ev in life_events:
        if ev.get("start_min") is not None and ev.get("end_min") is not None:
            busy.append({
                "start_min": int(ev["start_min"]),
                "end_min": int(ev["end_min"]),
                "kind": "life_event",
                "label": f"생활 일정: {ev['title']}",
            })

    # 4) 사용자 직접 고정 일정 (최우선 비충돌 보호)
    for pev in (prefs.get("pinned_events") or []):
        if not isinstance(pev, dict):
            continue
        pdate = str(pev.get("date") or today.get("date") or "")
        if pdate and pdate != str(today.get("date") or ""):
            continue
        ps = _parse_hhmm_min(pev.get("start"))
        pe = _parse_hhmm_min(pev.get("end"))
        if ps is not None and pe is not None and pe > ps:
            busy.append({
                "start_min": ps,
                "end_min": pe,
                "kind": "user_pinned",
                "label": f"사용자 고정: {str(pev.get('title') or '일정')[:40]}",
            })

    free_raw = _subtract_intervals([(wake, sleep)], [(b["start_min"], b["end_min"]) for b in busy])
    slots = []
    for s, e in free_raw:
        if st in ("day", "d1") and work_s is not None:
            tag = "before_work" if e <= work_s else "after_work"
            label = "출근 전 가용" if tag == "before_work" else "퇴근 후 가용"
        elif st == "night":
            tag = "before_work"
            label = "야간 출근 전 가용"
        elif st == "rest":
            tag = "post_night_afternoon"
            label = "비번 회복 후 가용"
        else:
            tag = "off_morning" if s < 720 else ("off_afternoon" if s < 1080 else "off_evening")
            label = "휴무 가용"
        slots.append({
            "start_min": s,
            "end_min": e,
            "start": _fmt_hhmm_min(s),
            "end": _fmt_hhmm_min(e),
            "minutes": e - s,
            "tag": tag,
            "label": label,
        })

    return {
        "date": today.get("date") or now.date().isoformat(),
        "shift_type": st,
        "shift_badge": today.get("badge") or "",
        "shift_label": today.get("type_label") or "",
        "shift_src": today.get("src") or "",
        "commute_from_ssot": True,
        "hardcoded_commute": False,
        "day_window": {"start": _fmt_hhmm_min(wake), "end": _fmt_hhmm_min(sleep), "source": "user_pref" if (prefs.get("wake_hhmm") or prefs.get("sleep_hhmm")) else "default_day_window"},
        "blocked": busy,
        "slots": slots,
        "total_free_min": sum(s["minutes"] for s in slots),
    }


def _norm_study_subject(raw: str) -> str | None:
    """공부앱 4과목(NCS·기계·법령·면접)만 정규화. 그 외 과목은 None으로 제외."""
    s = str(raw or "").strip()
    if not s:
        return None
    low = s.lower()
    if any(k in low for k in ("전과목", "전기", "etc", "기타")):
        return None
    if "ncs" in low or any(k in s for k in ("의사소통", "수리", "문제해결", "자원관리", "정보능력")):
        return "NCS"
    if "법령" in s or "law" in low or "철도안전" in s:
        return "법령"
    if "면접" in s or "interview" in low or low == "iv":
        return "면접"
    if "기계" in s or "역학" in s or "machine" in low or "mech" in low:
        return "기계"
    return None


def _read_study_signals(now: dt.datetime) -> dict:
    """study-v2 정본(study_review.db · study_planner.json · study_attempts.json) 읽기 전용 집계(복제 0)."""
    today_s = now.date().isoformat()
    out = {
        "source_ok": False,
        "allowed_subjects": list(ALLOWED_STUDY_SUBJECTS),
        "daily_goal_min": 180,
        "fsrs_due": {k: 0 for k in ALLOWED_STUDY_SUBJECTS},
        "fsrs_total": 0,
        "wrong_counts": {k: 0 for k in ALLOWED_STUDY_SUBJECTS},
        "weak_concepts": [],
        "top_wrong_sections": [],
        "today_solved": 0,
        "today_right": 0,
        "last_event_id": 0,
        "last_event_ts": "",
        "pack_counts": {},
    }
    planner = _read_json_safe(DASH / "data" / "study_planner.json", {})
    if isinstance(planner, dict):
        g = planner.get("goals") or {}
        if isinstance(g, dict) and isinstance(g.get("daily_min"), (int, float)) and g["daily_min"] > 0:
            out["daily_goal_min"] = int(g["daily_min"])

    # 4과목 팩 메타(존재 여부와 문항 수만 확인 — 복제 없음)
    for key, fn in (("NCS", "pack_v3_ncs.json"), ("기계", "pack_v3_mech.json"), ("법령", "pack_v3_law.json"), ("면접", "pack_v3_iv.json")):
        pk = _read_json_safe(DASH / "study-v2" / "data" / fn)
        if isinstance(pk, dict):
            out["pack_counts"][key] = int(pk.get("count") or len(pk.get("items") or []))

    # study_review.db 읽기 전용
    srdb = DASH / "data" / "study_review.db"
    if srdb.is_file():
        try:
            con = sqlite3.connect(f"file:{srdb}?mode=ro", uri=True, timeout=5)
            try:
                now_utc = now.astimezone(dt.timezone.utc)
                for subj, due_s in con.execute("SELECT subject, due FROM fsrs_cards").fetchall():
                    ns = _norm_study_subject(subj)
                    if not ns:
                        continue
                    out["fsrs_total"] += 1
                    try:
                        d_dt = dt.datetime.fromisoformat(str(due_s).replace("Z", "+00:00"))
                        if d_dt.tzinfo is None:
                            d_dt = d_dt.replace(tzinfo=KST)
                        if d_dt.astimezone(dt.timezone.utc) <= now_utc:
                            out["fsrs_due"][ns] += 1
                    except Exception:
                        pass
                sec_cnt: dict[tuple[str, str], int] = {}
                for subj, sec, wc in con.execute("SELECT subject, section, wrong_count FROM wrong").fetchall():
                    ns = _norm_study_subject(subj)
                    if not ns:
                        continue
                    w_val = max(1, int(wc or 1))
                    out["wrong_counts"][ns] += w_val
                    sk = (ns, str(sec or "핵심")[:36])
                    sec_cnt[sk] = sec_cnt.get(sk, 0) + w_val
                out["top_wrong_sections"] = [
                    {"subject": k[0], "section": k[1], "wrong_count": v}
                    for k, v in sorted(sec_cnt.items(), key=lambda x: -x[1])[:3]
                ]
                for ck, ws in con.execute("SELECT concept_key, weak_score FROM study_concept_weights ORDER BY weak_score DESC LIMIT 5").fetchall():
                    out["weak_concepts"].append({"concept": str(ck), "score": float(ws or 0)})
                ev_row = con.execute("SELECT id, ts FROM study_events ORDER BY id DESC LIMIT 1").fetchone()
                if ev_row:
                    out["last_event_id"] = int(ev_row[0] or 0)
                    out["last_event_ts"] = str(ev_row[1] or "")
                out["source_ok"] = True
            finally:
                con.close()
        except Exception:
            pass

    # 오늘 풀이 완료 집계(study_attempts.json 읽기 전용)
    att = _read_json_safe(DASH / "data" / "study_attempts.json", {})
    items = att.get("items") if isinstance(att, dict) else (att if isinstance(att, list) else [])
    for it in items or []:
        if not isinstance(it, dict):
            continue
        ts = str(it.get("ts") or it.get("date") or "")
        if ts.startswith(today_s):
            out["today_solved"] += 1
            if it.get("ok") is True or it.get("correct") is True:
                out["today_right"] += 1
    return out


def _allocate_in_slots(slots: list[dict], need_min: int, preferred_tag: str = "") -> tuple[list[dict], list[dict]]:
    """남은 가용시간 슬롯에서 need_min을 충돌 없이 잘라 배정하고 (배정 목록, 잔여 슬롯) 반환."""
    if need_min <= 0 or not slots:
        return [], list(slots)
    ordered_idx = sorted(
        range(len(slots)),
        key=lambda i: (0 if (preferred_tag and slots[i].get("tag") == preferred_tag) else 1, -slots[i]["minutes"], slots[i]["start_min"]),
    )
    rem = [dict(s) for s in slots]
    picked = []
    left = int(need_min)
    for idx in ordered_idx:
        if left <= 0:
            break
        s = rem[idx]
        avail = s["end_min"] - s["start_min"]
        if avail < 15:
            continue
        take = min(left, avail)
        picked.append({
            "start_min": s["start_min"],
            "end_min": s["start_min"] + take,
            "start": _fmt_hhmm_min(s["start_min"]),
            "end": _fmt_hhmm_min(s["start_min"] + take),
            "minutes": take,
            "tag": s["tag"],
            "label": s["label"],
        })
        s["start_min"] += take
        s["start"] = _fmt_hhmm_min(s["start_min"])
        s["minutes"] = s["end_min"] - s["start_min"]
        left -= take
    rem_clean = [s for s in rem if s["minutes"] >= 15]
    return picked, rem_clean


def _compute_study_plan(avail: dict, signals: dict, remaining_slots: list[dict], prefs: dict) -> tuple[dict, list[dict]]:
    """study-v2 4과목(NCS·기계·법령·면접) 한정 일일 학습 계획 및 가용시간 배치."""
    st = avail.get("shift_type") or "off"
    spref = prefs.get("study") if isinstance(prefs.get("study"), dict) else {}
    base_goal = int(spref.get("daily_min") or signals.get("daily_goal_min") or 180)
    mult = {"off": 1.0, "standby": 0.85, "d2": 0.85, "day": 0.65, "d1": 0.6, "night": 0.5, "rest": 0.25}.get(st, 0.5)
    free_min = sum(s["minutes"] for s in remaining_slots)
    if spref.get("daily_min"):
        target_min = min(base_goal, free_min)
        user_override = True
    else:
        target_min = min(int(round(base_goal * mult)), int(free_min * 0.75)) if free_min >= 20 else 0
        user_override = False
    done_est_min = int(signals.get("today_solved") or 0) * 2
    remaining_min = max(0, target_min - done_est_min)

    # 4과목 가중치 계산 (FSRS 복습 예정 + 오답 취약 + 사용자 명시 우선 과목)
    focus = _norm_study_subject(spref.get("focus_subject") or "")
    scores = {}
    for subj in ALLOWED_STUDY_SUBJECTS:
        due_n = int((signals.get("fsrs_due") or {}).get(subj) or 0)
        wrong_n = int((signals.get("wrong_counts") or {}).get(subj) or 0)
        base = due_n * 3 + wrong_n * 2 + (15 if subj == "면접" else 10)
        if focus == subj:
            base = int(base * 2.0) + 30
        scores[subj] = max(1, base)

    subject_mins = {k: 0 for k in ALLOWED_STUDY_SUBJECTS}
    if remaining_min > 0:
        # 면접 5~15분(짧은 구술/키워드), 나머지 3과목 비례 배분 (전부 4과목 한정!)
        iv_min = min(15, max(5, remaining_min // 6)) if remaining_min >= 20 else 0
        if focus == "면접":
            iv_min = min(remaining_min, max(iv_min, remaining_min // 2))
        subject_mins["면접"] = iv_min
        rest = remaining_min - iv_min
        core3 = ("기계", "법령", "NCS")
        tot3 = sum(scores[k] for k in core3)
        if rest > 0 and tot3 > 0:
            raw3 = [rest * scores[k] / tot3 for k in core3]
            base3 = [int(x) for x in raw3]
            for i in sorted(range(3), key=lambda j: -(raw3[j] - base3[j]))[: rest - sum(base3)]:
                base3[i] += 1
            for k, v in zip(core3, base3):
                subject_mins[k] = v

    blocks, rem_after = _allocate_in_slots(remaining_slots, remaining_min, preferred_tag=str(spref.get("preferred_slot") or ""))
    due_total = sum(int(v) for v in (signals.get("fsrs_due") or {}).values())
    top_weak = sorted(ALLOWED_STUDY_SUBJECTS, key=lambda k: -(int((signals.get("wrong_counts") or {}).get(k) or 0) + int((signals.get("fsrs_due") or {}).get(k) or 0)))
    plan = {
        "ok": True,
        "schema": "study_v2_daily_plan/v1",
        "allowed_subjects": list(ALLOWED_STUDY_SUBJECTS),
        "source_ok": bool(signals.get("source_ok")),
        "daily_goal_min": base_goal,
        "target_min": target_min,
        "today_solved": int(signals.get("today_solved") or 0),
        "done_est_min": done_est_min,
        "remaining_min": remaining_min,
        "fsrs_due_total": due_total,
        "fsrs_due_by_subject": dict(signals.get("fsrs_due") or {}),
        "wrong_by_subject": dict(signals.get("wrong_counts") or {}),
        "priority_subjects": top_weak,
        "subject_minutes": subject_mins,
        "top_wrong_sections": list(signals.get("top_wrong_sections") or []),
        "scheduled_blocks": blocks,
        "user_override": user_override or bool(focus),
        "focus_subject": focus,
    }
    return plan, rem_after


def _compute_reading_plan(remaining_slots: list[dict], prefs: dict) -> tuple[dict, list[dict]]:
    """reading-v2 정본(books.json · rv2_3pack_feed_cards.json) 읽기 전용으로 읽던 책·복습 지식 제시."""
    books_doc = _read_json_safe(DASH / "reading-v2" / "data" / "books.json", {})
    cards_doc = _read_json_safe(DASH / "reading-v2" / "data" / "rv2_3pack_feed_cards.json", {})
    books = books_doc.get("books") if isinstance(books_doc, dict) else []
    reading_books = [b for b in (books or []) if isinstance(b, dict) and b.get("status") == "읽는 중"]
    rpref = prefs.get("reading") if isinstance(prefs.get("reading"), dict) else {}
    pref_bid = str(rpref.get("preferred_book_id") or "").strip()

    chosen = None
    if pref_bid:
        chosen = next((b for b in (books or []) if isinstance(b, dict) and b.get("id") == pref_bid), None)
    if chosen is None and reading_books:
        # 진도가 가장 높은 읽는 중 책 우선 이어 읽기
        chosen = sorted(reading_books, key=lambda x: -float(x.get("progress") or 0))[0]

    cards = cards_doc.get("cards") if isinstance(cards_doc, dict) else []
    review_card = cards[0] if isinstance(cards, list) and cards else None

    need_min = 15 if chosen is not None else 0
    blocks, rem_after = _allocate_in_slots(remaining_slots, need_min, preferred_tag=str(rpref.get("preferred_slot") or ""))
    plan = {
        "ok": bool(chosen is not None),
        "schema": "reading_v2_slot_hint/v1",
        "source": "reading-v2/data/books.json + rv2_3pack_feed_cards.json (read_only)",
        "write_mode": "read_only_static_plus_localStorage",
        "app_url": "/reading-v2/",
        "reading_count": len(reading_books),
        "current_book": ({
            "id": chosen.get("id"),
            "title": chosen.get("title"),
            "progress_pct": int(round(float(chosen.get("progress") or 0) * 100)),
            "review_item": (chosen.get("review_items") or [""])[0],
        } if chosen else None),
        "other_reading": [
            {"id": b.get("id"), "title": b.get("title"), "progress_pct": int(round(float(b.get("progress") or 0) * 100))}
            for b in reading_books if not chosen or b.get("id") != chosen.get("id")
        ],
        "review_card": ({
            "id": review_card.get("id"),
            "question": review_card.get("question"),
            "action": review_card.get("action"),
        } if isinstance(review_card, dict) else None),
        "scheduled_slot": blocks[0] if blocks else None,
        "user_override": bool(pref_bid),
    }
    return plan, rem_after


def _load_opengym_module():
    name = "opengym_shift_adjuster_ssot"
    if name in sys.modules:
        return sys.modules[name]
    p = SCRIPTS / "opengym_shift_adjuster.py"
    spec = importlib.util.spec_from_file_location(name, str(p))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _count_schedule_conflicts(blocked: list[dict], blocks: list[tuple[int, int, str]]) -> int:
    """모든 배치 블록과 근무·생활·고정 차단 구간 사이의 시간 겹침(충돌) 수를 센다."""
    all_b = [(int(b["start_min"]), int(b["end_min"]), b.get("kind") or "blocked") for b in blocked] + list(blocks)
    all_b.sort(key=lambda x: (x[0], x[1]))
    conflicts = 0
    for i in range(len(all_b)):
        s1, e1, k1 = all_b[i]
        for j in range(i + 1, len(all_b)):
            s2, e2, k2 = all_b[j]
            if s2 >= e1:
                break
            # 차단 구간끼리의 중첩(예: 야간연장+회복)은 일정 배치 충돌이 아니다
            if k1 in ("blocked", "prev_night_shift", "shift_work", "shift_night", "post_night_end", "recovery_rest", "life_event", "user_pinned") and \
               k2 in ("blocked", "prev_night_shift", "shift_work", "shift_night", "post_night_end", "recovery_rest", "life_event", "user_pinned"):
                continue
            conflicts += 1
    return conflicts


def _check_no_forbidden_claims(texts: list[str]) -> list[str]:
    hits = []
    for t in texts:
        s = str(t or "")
        # 비의료·비승무판단 고지문 자체는 허용
        cleaned = s.replace("의학적 진단·재활 처방이나 승무 적합성 판단이 아니다", "").replace("의학적 진단이나 부상 재활 처방이 아니다", "")
        if _FORBIDDEN_CLAIM_RE.search(cleaned):
            hits.append(s[:120])
    return hits


def build_life_link(shift_brief: dict, now: dt.datetime, prev_state: dict | None = None) -> dict:
    """4경로(교번→study-v2→OpenGym→브리핑) + 독서·생활일정 비충돌 + 이벤트 기반 선택적 재계산(0토큰)."""
    today_s = (shift_brief.get("today") or {}).get("date") or now.date().isoformat()
    prev_ll = (prev_state or {}).get("life_link") if isinstance(prev_state, dict) else None
    if not isinstance(prev_ll, dict) or prev_ll.get("date") != today_s:
        prev_ll = None
    prev_fps = (prev_ll or {}).get("fingerprints") if isinstance(prev_ll, dict) else {}
    prev_fps = prev_fps if isinstance(prev_fps, dict) else {}

    prefs = _load_user_prefs()
    life_events = _load_life_items_ro(today_s)
    study_sig = _read_study_signals(now)
    og_mod = _load_opengym_module()
    og_paths = og_mod.Paths(dash=DASH, state_dir=STATE_DIR / "opengym_shift_adjuster")
    og_day = og_mod.load_canonical_day(today_s, paths=og_paths, office=OFFICE, emp=EMP)

    shift_rev = _load_shift_rev(SHIFT_DB, EMP)
    today_obj = shift_brief.get("today") or {}
    prev_obj = shift_brief.get("prev") or {}

    # 1) 경로별 입력 지문 계산 (무관한 경로는 직전 결과 그대로 보존!)
    fp_shift = _sha_obj({
        "rev": shift_rev,
        "today": {k: today_obj.get(k) for k in ("date", "type", "badge", "type_label", "start", "end", "leave_home", "home", "gwangan_exit_min", "src")},
        "prev_night_end": prev_obj.get("end") if prev_obj.get("type") == "night" else None,
        "consec": og_day.get("consecutive_work_days"),
    })
    fp_life = _sha_obj({
        "events": life_events,
        "pinned": prefs.get("pinned_events") or [],
        "wake": prefs.get("wake_hhmm"),
        "sleep": prefs.get("sleep_hhmm"),
    })
    fp_avail = _sha_obj({"shift": fp_shift, "life": fp_life})

    og_pref = prefs.get("opengym") if isinstance(prefs.get("opengym"), dict) else {}
    fp_opengym = _sha_obj({
        "avail": fp_avail,
        "shift_type": today_obj.get("type"),
        "consec": og_day.get("consecutive_work_days"),
        "og_pref": og_pref,
    })
    st_pref = prefs.get("study") if isinstance(prefs.get("study"), dict) else {}
    fp_study = _sha_obj({
        "avail": fp_avail,
        "opengym_slot": None,  # opengym 결정 후 최종 보강
        "daily_goal": study_sig.get("daily_goal_min"),
        "fsrs_due": study_sig.get("fsrs_due"),
        "wrong": study_sig.get("wrong_counts"),
        "today_solved": study_sig.get("today_solved"),
        "last_event_id": study_sig.get("last_event_id"),
        "st_pref": st_pref,
    })
    rd_pref = prefs.get("reading") if isinstance(prefs.get("reading"), dict) else {}
    books_doc_meta = _read_json_safe(DASH / "reading-v2" / "data" / "books.json", {})
    rd_books_sig = [
        (b.get("id"), b.get("status"), b.get("progress"))
        for b in (books_doc_meta.get("books") or []) if isinstance(b, dict)
    ] if isinstance(books_doc_meta, dict) else []
    fp_reading = _sha_obj({"avail": fp_avail, "books": rd_books_sig, "rd_pref": rd_pref})

    recomputed: list[str] = []
    preserved: list[str] = []
    now_iso = _iso(now)

    # 2) 가용시간 (교번 또는 생활일정이 바뀐 경우에만 재계산)
    if prev_ll and prev_fps.get("availability") == fp_avail and isinstance(prev_ll.get("availability"), dict):
        avail = prev_ll["availability"]
        preserved.append("availability")
    else:
        avail = _compute_availability(shift_brief, life_events, prefs, now)
        avail["recomputed_at"] = now_iso
        avail["plan_hash"] = _sha_obj(avail)
        recomputed.append("availability")

    # 3) OpenGym 운동 배치 (교번/가용시간/운동선호가 바뀐 경우에만 재계산)
    if prev_ll and prev_fps.get("opengym") == fp_opengym and isinstance(prev_ll.get("opengym"), dict):
        opengym_plan = prev_ll["opengym"]
        preserved.append("opengym")
    else:
        og_shift_in = {
            "date": today_s,
            "type": today_obj.get("type") or og_day.get("type") or "off",
            "consecutive_work_days": og_day.get("consecutive_work_days", 0),
            "start": today_obj.get("start") or "",
            "end": today_obj.get("end") or "",
            "source": today_obj.get("src") or og_day.get("source") or "",
        }
        opengym_plan = og_mod.schedule_workout_in_slots(
            og_shift_in,
            avail.get("slots") or [],
            sleep=og_pref.get("sleep_hours"),
            program_id=str(og_pref.get("program_id") or "upper_lower_2split"),
            rotation_index=int(og_pref.get("rotation_index") or 0),
            rest_days_before=int(og_pref.get("rest_days_before") or 0),
            night_sleep_after_night=og_pref.get("night_sleep_after_night"),
            user_pref=og_pref,
        )
        opengym_plan["recomputed_at"] = now_iso
        opengym_plan["plan_hash"] = _sha_obj({k: v for k, v in opengym_plan.items() if k != "recomputed_at"})
        recomputed.append("opengym")

    # OpenGym이 점유한 구간을 제외한 잔여 가용시간 슬롯 계산
    og_slot = opengym_plan.get("scheduled_slot")
    og_busy = [(int(og_slot["start_min"]), int(og_slot["end_min"]))] if isinstance(og_slot, dict) else []
    slots_after_og = []
    for s in (avail.get("slots") or []):
        for fs, fe in _subtract_intervals([(int(s["start_min"]), int(s["end_min"]))], og_busy):
            slots_after_og.append({
                "start_min": fs, "end_min": fe,
                "start": _fmt_hhmm_min(fs), "end": _fmt_hhmm_min(fe),
                "minutes": fe - fs, "tag": s["tag"], "label": s["label"],
            })

    # 4) study-v2 일일 학습 계획 (교번/가용시간/학습상태가 바뀐 경우에만 재계산 — 4과목 한정!)
    fp_study_full = _sha_obj({"base": fp_study, "og_slot": og_slot})
    if prev_ll and prev_fps.get("study") == fp_study_full and isinstance(prev_ll.get("study"), dict):
        study_plan = prev_ll["study"]
        preserved.append("study")
        st_busy = [(int(b["start_min"]), int(b["end_min"])) for b in (study_plan.get("scheduled_blocks") or [])]
        slots_after_study = []
        for s in slots_after_og:
            for fs, fe in _subtract_intervals([(int(s["start_min"]), int(s["end_min"]))], st_busy):
                slots_after_study.append({
                    "start_min": fs, "end_min": fe,
                    "start": _fmt_hhmm_min(fs), "end": _fmt_hhmm_min(fe),
                    "minutes": fe - fs, "tag": s["tag"], "label": s["label"],
                })
    else:
        study_plan, slots_after_study = _compute_study_plan(avail, study_sig, slots_after_og, prefs)
        study_plan["recomputed_at"] = now_iso
        study_plan["plan_hash"] = _sha_obj({k: v for k, v in study_plan.items() if k != "recomputed_at"})
        recomputed.append("study")

    # 5) reading-v2 독서 제시 (가용시간/책목록/선호가 바뀐 경우에만 재계산 — 학습 완료 이벤트만으로는 불변 유지!)
    #    단, 학습 슬롯과 물리적 충돌이 생기면 자동으로 재계산한다.
    prev_rd = (prev_ll or {}).get("reading") if isinstance(prev_ll, dict) else None
    prev_rd_slot = prev_rd.get("scheduled_slot") if isinstance(prev_rd, dict) else None
    rd_conflict = False
    if isinstance(prev_rd_slot, dict):
        rs, re_ = int(prev_rd_slot["start_min"]), int(prev_rd_slot["end_min"])
        for b in (study_plan.get("scheduled_blocks") or []):
            if not (re_ <= int(b["start_min"]) or rs >= int(b["end_min"])):
                rd_conflict = True
                break
        if isinstance(og_slot, dict) and not (re_ <= int(og_slot["start_min"]) or rs >= int(og_slot["end_min"])):
            rd_conflict = True
    if prev_ll and prev_fps.get("reading") == fp_reading and isinstance(prev_rd, dict) and not rd_conflict:
        reading_plan = prev_rd
        preserved.append("reading")
    else:
        reading_plan, _ = _compute_reading_plan(slots_after_study, prefs)
        reading_plan["recomputed_at"] = now_iso
        reading_plan["plan_hash"] = _sha_obj({k: v for k, v in reading_plan.items() if k != "recomputed_at"})
        recomputed.append("reading")

    # 6) 전체 비충돌 검증
    placed_blocks: list[tuple[int, int, str]] = []
    if isinstance(og_slot, dict):
        placed_blocks.append((int(og_slot["start_min"]), int(og_slot["end_min"]), "opengym"))
    for b in (study_plan.get("scheduled_blocks") or []):
        placed_blocks.append((int(b["start_min"]), int(b["end_min"]), "study"))
    rd_slot = reading_plan.get("scheduled_slot")
    if isinstance(rd_slot, dict):
        placed_blocks.append((int(rd_slot["start_min"]), int(rd_slot["end_min"]), "reading"))
    conflict_count = _count_schedule_conflicts(avail.get("blocked") or [], placed_blocks)

    # 7) 기존 브리핑용 오늘 필요한 행동 + 직전 대비 변경사항만 추출
    today_actions: list[str] = []
    sh_label = today_obj.get("type_label") or today_obj.get("badge") or "미확인"
    today_actions.append(f"교번({sh_label}) 기준 가용시간 {avail['total_free_min']}분 ({len(avail['slots'])}구간)")
    if study_plan["remaining_min"] > 0:
        s_top = ", ".join(f"{k} {v}분" for k, v in study_plan["subject_minutes"].items() if v > 0)
        first_sb = (study_plan.get("scheduled_blocks") or [None])[0]
        sb_txt = f" [{first_sb['start']}~{first_sb['end']}]" if first_sb else ""
        today_actions.append(f"공부 남은 {study_plan['remaining_min']}분{sb_txt}: {s_top} (복습 대기 {study_plan['fsrs_due_total']}개)")
    else:
        today_actions.append(f"공부 오늘 목표 달성({study_plan['today_solved']}문제 풀이 완료)")
    if isinstance(og_slot, dict):
        today_actions.append(f"운동 {opengym_plan['recommended']} {opengym_plan['duration_min']}분 [{og_slot['start']}~{og_slot['end']}] · {opengym_plan['session_name']}")
    else:
        today_actions.append(f"운동 {opengym_plan['recommended']} (회차 '{opengym_plan['session_name']}' 그대로 유지)")
    if reading_plan.get("current_book"):
        cb = reading_plan["current_book"]
        rd_t = f" [{rd_slot['start']}~{rd_slot['end']}]" if isinstance(rd_slot, dict) else ""
        today_actions.append(f"독서 '{cb['title']}'({cb['progress_pct']}%){rd_t} · 복습: {cb['review_item']}")
    if life_events:
        today_actions.append("생활 마감 " + ", ".join(f"{e['title']}({e['date']})" for e in life_events[:2]))

    changes_only: list[str] = []
    if prev_ll is None:
        changes_only.append(f"초기 연동 스냅샷 생성 ({sh_label}, 가용 {avail['total_free_min']}분)")
    else:
        if prev_fps.get("shift") != fp_shift:
            old_sh = (prev_ll.get("availability") or {}).get("shift_label") or (prev_ll.get("availability") or {}).get("shift_badge") or "?"
            old_free = (prev_ll.get("availability") or {}).get("total_free_min")
            changes_only.append(f"교번 변경({old_sh} → {sh_label}): 가용시간 {old_free}분 → {avail['total_free_min']}분")
        if prev_fps.get("life") != fp_life:
            changes_only.append(f"생활·고정 일정 변경: 마감/일정 {len(life_events)}건 반영")
        if "opengym" in recomputed:
            old_og = prev_ll.get("opengym") or {}
            changes_only.append(f"운동 재배치: {old_og.get('recommended')}({old_og.get('duration_min')}분) → {opengym_plan['recommended']}({opengym_plan['duration_min']}분)")
        if "study" in recomputed:
            old_st = prev_ll.get("study") or {}
            changes_only.append(f"공부 재계산: 남은 {old_st.get('remaining_min')}분 → {study_plan['remaining_min']}분 (오늘 풀이 {study_plan['today_solved']}문제)")
        if "reading" in recomputed:
            changes_only.append("독서 가용시간 제시 갱신")
    if changes_only:
        recomputed.append("briefing")
    else:
        preserved.append("briefing")

    forbidden_hits = _check_no_forbidden_claims(
        today_actions + changes_only + [opengym_plan.get("reason_line") or "", opengym_plan.get("notice") or ""]
    )
    return {
        "schema": "lifeapp.link.v1",
        "flag": LIFEAPP_LINK_FLAG,
        "date": today_s,
        "generated_at": now_iso,
        "recomputed_paths": recomputed,
        "preserved_paths": preserved,
        "fingerprints": {
            "shift": fp_shift,
            "life": fp_life,
            "availability": fp_avail,
            "opengym": fp_opengym,
            "study": fp_study_full,
            "reading": fp_reading,
        },
        "availability": avail,
        "study": study_plan,
        "opengym": opengym_plan,
        "reading": reading_plan,
        "life_deadlines": life_events,
        "briefing": {
            "today_actions": today_actions,
            "changes_only": changes_only,
            "has_changes": bool(changes_only),
            "conflicts": conflict_count,
        },
        "guardrails": {
            "no_new_db": True,
            "no_data_duplication": True,
            "no_hardcoded_commute": True,
            "study_4_subjects_only": set(study_plan["subject_minutes"].keys()) <= set(ALLOWED_STUDY_SUBJECTS),
            "no_medical_or_fitness_judgment": len(forbidden_hits) == 0,
            "forbidden_claim_hits": forbidden_hits,
            "zero_token": True,
        },
    }


def _sync_life_combo_brief_md(life_link: dict, now: dt.datetime) -> bool:
    """기존 브리핑(/api/brief/summary life_combo)이 읽는 00_아침_생활합본_최신.md의 4번째 줄만 안전 갱신."""
    if not _life_brief_md_on() or not isinstance(life_link, dict):
        return False
    br = life_link.get("briefing") or {}
    actions = br.get("today_actions") or []
    if not actions:
        return False
    summary_line = "- **생활 연동 오늘 행동**: " + " / ".join(actions[:3])
    path = ZERO_LIFE_COMBO
    try:
        existing_lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else [
            f"# 0토큰 아침 생활 합본 ({now.strftime('%Y-%m-%d %H:%M')})",
            "",
        ]
        out_lines = [ln for ln in existing_lines if not ln.strip().startswith("- **생활 연동 오늘 행동**:")]
        while out_lines and out_lines[-1] == "":
            out_lines.pop()
        out_lines.append(summary_line)
        out_lines.append("")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
        tmp.write_text("\n".join(out_lines), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def _disabled_payloads(now: dt.datetime):
    shift = {"schema": SCHEMA_SHIFT, "flag": FLAG, "enabled": False, "generated_at": _iso(now), "source_ok": False}
    ops = {"schema": SCHEMA_OPS, "flag": FLAG, "enabled": False, "generated_at": _iso(now), "source_ok": False}
    return shift, ops


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="대시보드 루트에 기록(기본 동작)")
    ap.add_argument("--dry", action="store_true", help="파일 쓰지 않고 요약만 출력")
    ap.add_argument("--now", default="", help="시뮬레이션용 현재 시각 ISO")
    a = ap.parse_args()
    now = dt.datetime.fromisoformat(a.now) if a.now else _now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=KST)

    if not _flag_on():
        shift, ops = _disabled_payloads(now)
    else:
        shift = build_shift_brief(now)
        if _life_link_on() and shift.get("source_ok"):
            prev_state = _read_json_safe(STATE_PATH, None)
            try:
                shift["life_link"] = build_life_link(shift, now, prev_state=prev_state)
            except Exception as exc:  # noqa: BLE001
                shift["life_link"] = {"schema": "lifeapp.link.v1", "ok": False, "error": str(exc)[:160]}
        ops = build_ops_summary(now)

    if a.dry:
        print(json.dumps({"shift": {k: shift.get(k) for k in ("schema", "enabled", "source_ok", "source_error", "anchor_date", "today", "prev", "next_work", "ov_count", "life_link")},
                          "ops": {k: ops.get(k) for k in ("schema", "enabled", "source_ok", "source_error", "actual", "self_report", "agents", "timeline", "redis_bus")}},
                         ensure_ascii=False))
        return 0

    # OPS20_PRESERVE_KEYS: 같은 정본 JSON을 쓰는 refresh_home_ops_0tok.py의
    # ops/ops20 블록과 skill_factory 블록을 덮어쓰기로 지우지 않는다(270102-OPS-SSOT-20M-01).
    try:
        _prev_ops = json.loads(OUT_OPS.read_text(encoding="utf-8"))
        for _k in ("ops", "ops20", "skill_factory"):
            if _k in _prev_ops and _k not in ops:
                ops[_k] = _prev_ops[_k]
    except Exception:
        pass
    _atomic_write(OUT_SHIFT, shift)
    _atomic_write(OUT_OPS, ops)
    try:
        _atomic_write(STATE_PATH, shift)
    except Exception:
        pass
    if _life_link_on() and isinstance(shift.get("life_link"), dict) and shift["life_link"].get("briefing"):
        _sync_life_combo_brief_md(shift["life_link"], now)
    if shift.get("enabled") is False:
        print("[homev2_brief] %s disabled (HOMEV2_SHIFT_BRIEF_V1=0 → 신규 블록 숨김)" % _iso(now))
        return 0
    t = (shift.get("today") or {}).get("badge") or "-"
    act = ops.get("actual") or {}
    print("[homev2_brief] %s shift=%s today=%s ops: done=%s/%s doing=%s blocked=%s decision=%s | %s" % (
        _iso(now), "ok" if shift.get("source_ok") else "FAIL", t,
        act.get("done_today_verified"), act.get("done_today"), act.get("in_progress"),
        act.get("blocked"), act.get("decision"), (ops.get("core_actions") or {}).get("line") or "핵심 3행동 확인 없음"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
