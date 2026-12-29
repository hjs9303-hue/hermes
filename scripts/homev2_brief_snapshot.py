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
import importlib.util
import json
import os
import re
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
DASH = HERMES / "services" / "runtime" / "dashboard"
SCRIPTS = HERMES / "scripts"
STATE_DIR = HERMES / "state"
SHIFT_DB = DASH / "shift_dia.db"
SHIFT_DATA = DASH / "shift_data.json"
QUEUE_DB = STATE_DIR / "queue.db"
RUNS_DIR = STATE_DIR / "work_core_runs"
BASELINE_PATH = STATE_DIR / "homev2_ops_baseline.json"
STATE_PATH = STATE_DIR / "homev2_shift_brief.json"
RUNS_CACHE_PATH = STATE_DIR / "homev2_runs_cache.json"   # HB_RUNS_CACHE_V1: work_core_runs 영수증 지문 캐시
OUT_SHIFT = DASH / "homev2_shift_brief.json"
OUT_OPS = DASH / "homev2_ops_summary.json"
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
        ops = build_ops_summary(now)

    if a.dry:
        print(json.dumps({"shift": {k: shift.get(k) for k in ("schema", "enabled", "source_ok", "source_error", "anchor_date", "today", "prev", "next_work", "ov_count")},
                          "ops": {k: ops.get(k) for k in ("schema", "enabled", "source_ok", "source_error", "actual", "self_report", "agents", "timeline", "redis_bus")}},
                         ensure_ascii=False)[:4000])
        return 0

    _atomic_write(OUT_SHIFT, shift)
    _atomic_write(OUT_OPS, ops)
    try:
        _atomic_write(STATE_PATH, shift)
    except Exception:
        pass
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
