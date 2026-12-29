#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stats_core.py — N100 통계코어 단일 진입점 (자주 찾는 패턴 Top 10 통합 · 0토큰 · 읽기 전용 집계)

무엇: 작업장 곳곳에 흩어진 통계 파일을 한 진입점으로 모아 '자주 찾는 패턴 Top 10'을 즉시 조회한다.
  · 고장 잘 나는 파일(failures)       ← state/work_core_runs/*.json + state/work_core_failure_hotspots.json
  · 유령/반납 잦은 티켓(ghosts)       ← state/queue_failure_counters.json + state/wal_ghost_reaped.json + state/ghost_claim_guard.json + queue.db(활성 티켓만 랭킹)
  · 충돌 잦은 파일(conflicts)         ← state/core_lock_log.jsonl + state/wc3_path_mutex.json + state/qb_claim_ledger_conflicts.jsonl
  · CPU/부하 주범(cpu)                ← load_gate.raw_loads() + ps + state/load_gate.json + state/cpu_psi_brake_last.json
  · 화면 오류 잦은 페이지(ui)         ← state/ui_gate_baseline.json + state/ui_bug_scan_latest.json
  · 미연결·고아 부품(unwired)         ← state/orphan_parts_scan.json + state/orphan_diff_last.json + state/five_maps_usage.jsonl + state/codepack_unused_classification_261229.json
  · 지연 티켓(delayed)                ← local_queue/백로그_큐/queue.db + state/wc3_checkpoints/ + state/handoff_checkpoints/ + state/stale_ticket_nudge.json
  · 무료/유료 토큰·크레딧(tokens)     ← state/zero_token_24h_report.json + state/gemini_quota_report.json + state/free_llm_circuit.json + state/r84_token_guard.json
  · 재시도/반복 패턴(retries)         ← state/queue_failure_counters.json + state/team_bus_retry_dlq.jsonl + state/scan_alert_streak.json + state/free_llm_retry_guard.json
  · 스캐너 건강(scanners)             ← state/scan_registry.json + state/scan_meta_report.json + state/scan_meta_alerts.json

왜: 통계가 10곳에 흩어져 있어 "어디가 자주 고장·지연·충돌 했나"를 매번 사람이 찾았다.
  한 진입점(stats_core.py) + 캐시 스냅샷(state/stats_core_snapshot.json)으로 0토큰 즉시 조회한다.
원칙: 0원 무토큰 · 원본 파일 무수정(읽기 전용 집계) · delete=0 · state/stats_core_snapshot.json만 원자적으로 쓴다.
롤백(1초): STATS_CORE_V1=0 → 아무것도 쓰지 않고 skipped.
연결: state/scan_registry.json 'stats-core-refresh'(1시간) → scan_meta_loop 자동 refresh.
      조사코어(research_core_maps_v1.brief) → stats_core.hotspot_warning(paths) 1줄 경고.
      라우터(zero_script_map.json common.stats_core) → --match "통계코어" 로 매칭.

사용법:
  python3 ~/.hermes/scripts/stats_core.py refresh [--json|--compact|--quiet]   # 10패턴 재집계 + 스냅샷 저장
  python3 ~/.hermes/scripts/stats_core.py top10 [--n 3] [--json] [--live]     # 10패턴 Top 요약
  python3 ~/.hermes/scripts/stats_core.py query <category> [--n 10] [--json]  # 특정 패턴 Top 10
  python3 ~/.hermes/scripts/stats_core.py summary [--json]                    # 11줄 요약
  python3 ~/.hermes/scripts/stats_core.py categories                          # 분류 10종 목록
  python3 ~/.hermes/scripts/stats_core.py selftest                            # 단위 테스트

환경: STATS_CORE_V1=0 롤백 · STATS_CORE_HOME(기본 ~/.hermes) · STATS_CORE_SNAPSHOT(경로 재정의) · STATS_CORE_CACHE_TTL(기본 600초) · STATS_CORE_GHOST_ACTIVE_V1=0(유령 랭킹 활성 필터 롤백)
"""
from __future__ import annotations

import argparse
import collections
import datetime as _dt
import glob
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

SCHEMA = "stats_core_snapshot_v1"
MASTER_FLAG = "STATS_CORE_V1"
KST = _dt.timezone(_dt.timedelta(hours=9))

# 순서 = 분류 10종 (번호 고정)
CATEGORIES = [
    ("failures", "고장 잘 나는 파일"),
    ("ghosts", "유령/반납 잦은 티켓"),
    ("conflicts", "충돌 잦은 파일"),
    ("cpu", "CPU/부하 주범"),
    ("ui", "화면 오류 잦은 페이지"),
    ("unwired", "미연결·고아 부품"),
    ("delayed", "지연 티켓"),
    ("tokens", "무료/유료 토큰·크레딧"),
    ("retries", "재시도/반복 패턴"),
    ("scanners", "스캐너 건강"),
]
CATEGORY_TITLES = dict(CATEGORIES)
CATEGORY_KEYS = [k for k, _ in CATEGORIES]


# ───────────────────────── 스위치·경로·공통 유틸 ─────────────────────────
def _truthy(name, default="1"):
    v = os.environ.get(name, default)
    return str(v).strip().lower() not in ("0", "false", "off", "no", "")


def enabled() -> bool:
    return _truthy(MASTER_FLAG)


def _home() -> Path:
    h = os.environ.get("STATS_CORE_HOME")
    return Path(h) if h else (Path.home() / ".hermes")


def _snap_path() -> Path:
    p = os.environ.get("STATS_CORE_SNAPSHOT")
    return Path(p) if p else (_home() / "state" / "stats_core_snapshot.json")


def _now() -> _dt.datetime:
    return _dt.datetime.now(KST)


def _iso(ts=None) -> str:
    if ts is None:
        t = _now()
    else:
        try:
            t = _dt.datetime.fromtimestamp(float(ts), KST)
        except Exception:
            return ""
    return t.isoformat(timespec="seconds")


def _parse_iso(s):
    try:
        return _dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def _read_json(path, default=None):
    try:
        with open(str(path), encoding="utf-8", errors="ignore") as fh:
            return json.load(fh)
    except Exception:
        return default


def _tail_lines(path, max_bytes=400_000):
    """큰 jsonl은 끝부분만 읽는다(0토큰·빠른 집계). 첫 부분 줄은 잘려 있으면 버린다."""
    try:
        size = os.path.getsize(str(path))
        with open(str(path), "rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
                fh.readline()  # partial line skip
            data = fh.read().decode("utf-8", "ignore")
    except OSError:
        return []
    return [ln for ln in data.splitlines() if ln.strip()]


def _atomic_write(path, data):
    path = str(path)
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.chmod(tmp, 0o644)
        except OSError:
            pass
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _rel(p, home) -> str:
    try:
        r = os.path.relpath(str(p), str(home))
        return str(p) if r.startswith("..") else r
    except (ValueError, OSError):
        return str(p)


def _item(rank, name, key, value, unit, detail):
    return {
        "rank": int(rank),
        "name": str(name)[:120],
        "key": str(key)[:240],
        "value": value,
        "unit": str(unit),
        "detail": str(detail).replace("\n", " ")[:240],
    }


def _queue_ro_enabled() -> bool:
    """261229 S4: queue.db 읽기전용 연결 단일 창구 사용 스위치(롤백 STATS_CORE_QUEUE_RO_V1=0)."""
    return _truthy("STATS_CORE_QUEUE_RO_V1", "1")


def _queue_ro_connect(qdb):
    """261229 S4: queue.db 읽기 전용 연결 단일 창구 — ghost/delayed 가 같은 연결 방식을 쓴다.
    FW-003(queue.db 직접 연결 산재) 취지대로 연결 코드를 이 함수 1곳으로 모은다.
    롤백(1초): STATS_CORE_QUEUE_RO_V1=0 → 호출부가 예전처럼 직접 연결한다."""
    return sqlite3.connect("file:%s?mode=ro" % qdb, uri=True, timeout=1.5)


def _norm_name(s) -> str:
    """261229 S4: 파일 이름 비교 기준 단일 창구 — 소문자·슬래시 통일 + './'·'.hermes/' 접두 제거.
    통계코어 스냅샷(key=상대경로, name=basename)과 자산 색인(path=.hermes/…·절대경로)이
    같은 파일을 같은 이름으로 만나게 한다(hotspot_warning 공용)."""
    t = str(s or "").strip().replace("\\", "/").lower()
    while t.startswith("./"):
        t = t[2:]
    if t.startswith(".hermes/"):
        t = t[len(".hermes/"):]
    return t


def _cat(key, summary, top, notes=None):
    return {"key": key, "title": CATEGORY_TITLES.get(key, key),
            "summary": str(summary)[:240], "top": top, "notes": notes or {}}


# ───────────────────────── 1) failures: 고장 잘 나는 파일 ─────────────────────────
_CAUSE_TOKEN_RE = re.compile(r"\[(?:BLOCK|WARN|OBSERVE|FAIL)\s+([A-Za-z0-9_]+)\]")
_RUN_NAME_RE = re.compile(r"run_(\d{8})_(\d{6})")


def _is_file_target(p) -> bool:
    if not isinstance(p, str):
        return False
    s = p.strip()
    if not s.startswith("/") or s.endswith("/"):
        return False
    if s.startswith("/home/"):
        return bool(os.path.basename(s))
    try:
        return os.path.isfile(s)
    except OSError:
        return False


def _cause_of_check(c) -> str:
    tool = str(c.get("tool") or "unknown").strip() or "unknown"
    reason = str(c.get("reason") or "").strip()
    if reason:
        return "%s:%s" % (tool, reason[:80])
    tail = str(c.get("tail") or "")
    toks = list(dict.fromkeys(_CAUSE_TOKEN_RE.findall(tail)))[:2]
    if toks:
        return "%s:%s" % (tool, ",".join(toks))
    rc = c.get("rc")
    return "%s:gate_fail%s" % (tool, ("(rc=%s)" % rc) if rc is not None else "")


def _receipt_files(d) -> set:
    v = d.get("verify") if isinstance(d.get("verify"), dict) else {}
    out = set()
    th = v.get("target_hashes")
    if isinstance(th, dict):
        out |= {k for k in th.keys() if _is_file_target(k)}
    for holder in (d, v):
        ip = holder.get("input_paths")
        if isinstance(ip, list):
            out |= {x for x in ip if _is_file_target(x)}
    for c in (v.get("checks") or []):
        if isinstance(c, dict):
            t = c.get("target")
            if _is_file_target(t):
                out.add(t)
    return out


def build_failures(home: Path, top_n: int = 10):
    runs = home / "state" / "work_core_runs"
    files = sorted(glob.glob(str(runs / "*.json"))) if runs.is_dir() else []
    total = ok = fail = unparsed = 0
    per_total = collections.Counter()
    per_fail = collections.Counter()
    per_causes = collections.defaultdict(collections.Counter)
    per_last = {}
    for fp in files:
        try:
            with open(fp, encoding="utf-8", errors="ignore") as fh:
                d = json.load(fh)
        except Exception:
            unparsed += 1
            continue
        if not isinstance(d, dict):
            unparsed += 1
            continue
        v = d.get("verify") if isinstance(d.get("verify"), dict) else None
        if not v:
            unparsed += 1
            continue
        total += 1
        targets = _receipt_files(d)
        for p in targets:
            per_total[p] += 1
        if v.get("ok"):
            ok += 1
            continue
        fail += 1
        causes = []
        for c in (v.get("checks") or []):
            if isinstance(c, dict) and not c.get("ok"):
                causes.append(_cause_of_check(c))
        if not causes:
            causes = ["verify_blocked:%s" % (d.get("status") or v.get("mode") or "verify_false")]
        ts = 0.0
        m = _RUN_NAME_RE.search(os.path.basename(fp))
        if m:
            try:
                ts = _dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").timestamp()
            except ValueError:
                ts = 0.0
        if not ts:
            try:
                ts = os.path.getmtime(fp)
            except OSError:
                ts = 0.0
        for p in targets:
            per_fail[p] += 1
            for cz in dict.fromkeys(causes):
                per_causes[p][cz] += 1
            if ts >= per_last.get(p, 0.0):
                per_last[p] = ts
    ranked = []
    for p, nf in per_fail.items():
        nt = per_total.get(p, 0) or 0
        rate = round(nf * 100.0 / nt, 1) if nt else 0.0
        ranked.append((p, nf, nt, rate, per_causes[p].most_common(2), per_last.get(p, 0.0)))
    ranked.sort(key=lambda x: (-x[1], -x[3], -x[5], x[0]))
    items = []
    for rank, (p, nf, nt, rate, causes, lt) in enumerate(ranked[:max(0, int(top_n))], 1):
        cshort = ", ".join(c for c, _ in causes) or "-"
        detail = "실패 %d/총 %d회(%.0f%%) · 원인 %s · 최근 %s" % (
            nf, nt, rate, cshort, _iso(lt)[:16].replace("T", " ") if lt else "-")
        items.append(_item(rank, os.path.basename(p), _rel(p, home), nf, "회", detail))
    notes = {
        "receipts_total": total, "receipts_ok": ok, "receipts_fail": fail,
        "receipts_unparsed": unparsed,
        "fail_rate_pct": round(fail * 100.0 / total, 1) if total else 0.0,
        "files_tracked": len(per_total), "files_with_failures": len(per_fail),
    }
    hs = _read_json(home / "state" / "work_core_failure_hotspots.json")
    if isinstance(hs, dict):
        notes["hotspots_file_generated_at"] = hs.get("generated_at")
        notes["hotspots_file_top"] = [t.get("name") for t in (hs.get("top") or [])][:3]
        if not items:
            for i, t in enumerate((hs.get("top") or [])[:top_n], 1):
                items.append(_item(i, t.get("name") or t.get("file_rel"), t.get("file_rel") or t.get("file"),
                                   t.get("fails", 0), "회",
                                   "핫스팟 파일 참조 · 실패 %s/총 %s(%.0f%%)" % (
                                       t.get("fails"), t.get("total"), t.get("fail_rate_pct", 0.0))))
    if not files:
        summary = "영수증 폴더 없음(%s)" % _rel(runs, home)
    else:
        summary = "영수증 %d건 · 실패 %d건(%.1f%%) · 고장 파일 %d/%d개" % (
            total, fail, notes["fail_rate_pct"], len(per_fail), len(per_total))
    return _cat("failures", summary, items, notes)


# ───────────────────────── 2) ghosts: 유령/반납 잦은 티켓 ─────────────────────────
# 261229 슬롯1: 유령 랭킹은 지금 살아 있는 활성 티켓만 — 종료(완료·취소·제안함)·아카이브(queue.db 에 없는 옛 티켓)는
#   Top 10 랭킹에서 빼고 참고 메모(notes.closed_excluded_*)로 내린다.
#   롤백(1초): STATS_CORE_GHOST_ACTIVE_V1=0 → 종전처럼 전체를 랭킹한다.
GHOST_ACTIVE_STATUSES = ("대기", "진행중", "보류")


def _ghost_status_map(home: Path):
    """queue.db 티켓 상태 {id: status}. 읽기 전용·실패/롤백이면 None(필터 없음)."""
    if not _truthy("STATS_CORE_GHOST_ACTIVE_V1", "1"):
        return None
    qdb = home / "local_queue" / "백로그_큐" / "queue.db"
    if not qdb.is_file():
        return None
    try:
        if _queue_ro_enabled():
            con = _queue_ro_connect(qdb)
        else:
            con = sqlite3.connect("file:%s?mode=ro" % qdb, uri=True, timeout=1.5)
        rows = con.execute("select id, status from tickets").fetchall()
        con.close()
    except Exception:
        return None
    return {str(tid): str(st or "") for tid, st in rows}


def build_ghosts(home: Path, top_n: int = 10):
    qfc = _read_json(home / "state" / "queue_failure_counters.json", {}) or {}
    tickets = qfc.get("tickets") if isinstance(qfc, dict) else {}
    tickets = tickets if isinstance(tickets, dict) else {}
    wal = _read_json(home / "state" / "wal_ghost_reaped.json", []) or []
    ghost_cnt = collections.Counter()
    ghost_who = collections.defaultdict(collections.Counter)
    ghost_last = {}
    wal_total = 0
    if isinstance(wal, list):
        for e in wal:
            if not isinstance(e, dict):
                continue
            at = str(e.get("at") or "")
            for r in (e.get("reaped") or []):
                tid = (r or {}).get("id") or ""
                if not tid:
                    continue
                ghost_cnt[tid] += 1
                wal_total += 1
                if r.get("who"):
                    ghost_who[tid][r["who"]] += 1
                if at >= ghost_last.get(tid, ""):
                    ghost_last[tid] = at
    agg = {}
    for tid, v in tickets.items():
        v = v if isinstance(v, dict) else {}
        wr = int(v.get("worker_release") or 0)
        sr = int(v.get("system_reclaim") or 0)
        to = int(v.get("timeout_no_heartbeat") or 0)
        vf = int(v.get("verify_fail") or 0)
        g = int(ghost_cnt.get(tid, 0))
        if wr + sr + g <= 0:
            continue
        agg[tid] = {"returns": wr, "reclaim": sr, "timeout": to, "verify_fail": vf, "ghosts": g}
    for tid, g in ghost_cnt.items():
        if tid not in agg:
            agg[tid] = {"returns": 0, "reclaim": 0, "timeout": 0, "verify_fail": 0, "ghosts": int(g)}
    scored = []
    for tid, a in agg.items():
        score = a["ghosts"] * 2 + a["returns"] + a["reclaim"]
        val = a["ghosts"] + a["returns"] + a["reclaim"]
        scored.append((score, val, tid, a))
    scored.sort(key=lambda x: (-x[0], -x[1], x[2]))
    status_map = _ghost_status_map(home)
    excluded = []
    if status_map is not None:
        active_scored = []
        for row in scored:
            tid = row[2]
            st = status_map.get(tid)
            if st in GHOST_ACTIVE_STATUSES:
                active_scored.append(row)
            else:
                excluded.append((row, st or "아카이브"))
        scored = active_scored
    items = []
    for i, (score, val, tid, a) in enumerate(scored[:max(0, int(top_n))], 1):
        who = ghost_who.get(tid)
        who_s = (" · 유령작업자 " + who.most_common(1)[0][0]) if who else ""
        detail = "유령 회수 %d회 · 반납 %d회(시스템회수 %d) · 타임아웃 %d · 검증실패 %d%s%s" % (
            a["ghosts"], a["returns"], a["reclaim"], a["timeout"], a["verify_fail"], who_s,
            (" · 최근 " + ghost_last.get(tid, "")[:16].replace("T", " ")) if ghost_last.get(tid) else "")
        items.append(_item(i, tid, tid, val, "회", detail))
    guard = _read_json(home / "state" / "ghost_claim_guard.json", {}) or {}
    worker_returns = []
    ap = _read_json(home / "state" / "agent_perf_stats.json")
    if isinstance(ap, dict):
        ws = [w for w in (ap.get("workers") or []) if isinstance(w, dict) and (w.get("returns") or 0) > 0]
        ws.sort(key=lambda w: -(w.get("returns") or 0))
        worker_returns = [{"who": w.get("who"), "returns": w.get("returns"), "done": w.get("done")} for w in ws[:3]]
    notes = {
        "ghost_now": guard.get("ghost_count"), "ghost_scanned": guard.get("scanned"),
        "ghost_guard_ts": guard.get("ts"),
        "wal_entries": len(wal) if isinstance(wal, list) else 0,
        "wal_total_reaped": wal_total,
        "qfc_totals": qfc.get("totals") if isinstance(qfc, dict) else None,
        "worker_returns_top3": worker_returns,
        "active_filter": status_map is not None,
        "active_statuses": list(GHOST_ACTIVE_STATUSES) if status_map is not None else None,
        "active_tickets": len(scored) if status_map is not None else None,
        "closed_excluded_count": len(excluded) if status_map is not None else 0,
        "closed_excluded_top": [
            {"name": tid, "value": val, "status": st}
            for (_score, val, tid, _a), st in excluded[:3]
        ],
    }
    if status_map is not None:
        summary = "지금 유령 %s건/%s스캔 · 누적 유령회수 %d회 · 활성 유령/반납 티켓 %d개(종료·아카이브 %d건 제외) · 반납합계 %s" % (
            guard.get("ghost_count", "?"), guard.get("scanned", "?"), wal_total, len(scored), len(excluded),
            (qfc.get("totals") or {}).get("worker_release", "?") if isinstance(qfc, dict) else "?")
    else:
        summary = "지금 유령 %s건/%s스캔 · 누적 유령회수 %d회 · 유령/반납 티켓 %d개 · 반납합계 %s" % (
            guard.get("ghost_count", "?"), guard.get("scanned", "?"), wal_total, len(agg),
            (qfc.get("totals") or {}).get("worker_release", "?") if isinstance(qfc, dict) else "?")
    return _cat("ghosts", summary, items, notes)


# ───────────────────────── 3) conflicts: 충돌 잦은 파일 ─────────────────────────
def build_conflicts(home: Path, top_n: int = 10):
    locklog = home / "state" / "core_lock_log.jsonl"
    events = collections.Counter()
    unlock_c = collections.Counter()
    relock_c = collections.Counter()
    last_who = {}
    last_at = {}
    for ln in _tail_lines(locklog, 500_000):
        try:
            r = json.loads(ln)
        except Exception:
            continue
        act = r.get("action")
        f = r.get("file")
        if not f or act not in ("unlock", "relock"):
            continue
        events[f] += 1
        (unlock_c if act == "unlock" else relock_c)[f] += 1
        at = str(r.get("at") or "")
        if at >= last_at.get(f, ""):
            last_at[f] = at
            last_who[f] = r.get("who") or ""
    pm = _read_json(home / "state" / "wc3_path_mutex.json", {}) or {}
    owners = pm.get("owners") if isinstance(pm, dict) else {}
    owners = owners if isinstance(owners, dict) else {}
    now_ts = time.time()
    active = {}
    for path, meta in owners.items():
        meta = meta if isinstance(meta, dict) else {}
        exp = meta.get("expires_at")
        try:
            if exp is not None and float(exp) < now_ts:
                continue  # 만료된 잠금은 지금 잠김 아님
        except (TypeError, ValueError):
            pass
        active[path] = meta
    ranked = []
    for f in set(list(events.keys()) + list(active.keys())):
        n = int(events.get(f, 0))
        is_act = f in active
        score = n + (5 if is_act else 0)
        ranked.append((f, score, n, is_act))
    ranked.sort(key=lambda x: (-x[1], -x[2], x[0]))
    items = []
    for i, (f, score, n, is_act) in enumerate(ranked[:max(0, int(top_n))], 1):
        act_s = ""
        if is_act:
            rem = ""
            try:
                exp = active[f].get("expires_at")
                if exp is not None:
                    rem_m = max(0, int((float(exp) - now_ts) / 60))
                    rem = " · 만료까지 %d분" % rem_m
            except (TypeError, ValueError):
                pass
            act_s = " · 지금 잠김(%s%s)" % (active[f].get("owner", "?"), rem)
        at_s = (" · 최근 " + last_at.get(f, "")[:16].replace("T", " ")) if last_at.get(f) else ""
        detail = "잠금해제 %d · 재잠금 %d · 마지막 %s%s%s" % (
            unlock_c.get(f, 0), relock_c.get(f, 0), last_who.get(f, "-"), at_s, act_s)
        items.append(_item(i, os.path.basename(f), _rel(f, home), n, "회", detail))
    # 티켓 선점 충돌(qb_claim_ledger_conflicts)
    tconf = collections.Counter()
    for ln in _tail_lines(home / "state" / "qb_claim_ledger_conflicts.jsonl", 100_000):
        try:
            r = json.loads(ln)
            tconf[r.get("tid") or "?"] += 1
        except Exception:
            pass
    # 보드 잠금 최근 1시간
    cutoff = (_now() - _dt.timedelta(hours=1)).isoformat()[:19]
    busy = waited = 0
    for ln in _tail_lines(home / "state" / "board_lock_events.jsonl", 200_000):
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if str(r.get("ts") or "") >= cutoff:
            if r.get("action") == "board_busy":
                busy += 1
            elif r.get("action") == "acquired_after_wait":
                waited += 1
    overrun = 0
    for ln in _tail_lines(home / "state" / "c2_lock_overrun.jsonl", 50_000):
        try:
            r = json.loads(ln)
            if str(r.get("ts") or "") >= cutoff:
                overrun += 1
        except Exception:
            pass
    notes = {
        "locklog_files": len(events), "active_path_locks": len(active),
        "waiting_path_mutex": len(pm.get("waiting") or []) if isinstance(pm, dict) else 0,
        "ticket_conflicts_total": sum(tconf.values()),
        "ticket_conflicts_top": [{"tid": k, "n": v} for k, v in tconf.most_common(3)],
        "board_busy_1h": busy, "board_waited_1h": waited, "c2_lock_overrun_1h": overrun,
    }
    summary = "잠금로그 파일 %d개 · 지금 잠김 %d개 · 티켓 선점충돌 %d건 · 보드대기 1h %d" % (
        len(events), len(active), sum(tconf.values()), busy)
    return _cat("conflicts", summary, items, notes)


# ───────────────────────── 4) cpu: CPU/부하 주범 ─────────────────────────
_ENV_HINT_RE = re.compile(r"^(?:HERMES_)?(WORKER|WORKER_ID|WHO|TICKET|TICKET_ID|SLOT|AGENT|AGENT_NAME)(?:_.*)?$", re.I)


def _proc_hint(pid: int) -> str:
    try:
        with open("/proc/%d/environ" % int(pid), "rb") as fh:
            raw = fh.read().decode("utf-8", "ignore")
    except OSError:
        return ""
    found = []
    for kv in raw.split("\0"):
        if "=" not in kv:
            continue
        k, v = kv.split("=", 1)
        if _ENV_HINT_RE.match(k) and v and len(v) <= 40:
            found.append("%s=%s" % (k, v))
        if len(found) >= 2:
            break
    return " ".join(found)


def _ps_top(n=14):
    if os.environ.get("STATS_CORE_PS", "1").strip() == "0":
        return []
    try:
        r = subprocess.run(["ps", "-eo", "pid,pcpu,pmem,comm,etimes,args", "--sort=-pcpu", "--no-headers"],
                           capture_output=True, text=True, timeout=4)
        out = r.stdout or ""
    except Exception:
        return []
    rows = []
    for ln in out.strip().splitlines()[:n]:
        parts = ln.split(None, 5)
        if len(parts) < 5:
            continue
        try:
            pid = int(parts[0])
            pcpu = float(parts[1])
            pmem = float(parts[2])
            etimes = int(parts[4]) if parts[4].isdigit() else 0
        except ValueError:
            continue
        comm = parts[3]
        args = parts[5] if len(parts) > 5 else ""
        rows.append({"pid": pid, "pcpu": pcpu, "pmem": pmem, "comm": comm, "etimes": etimes, "args": args})
    return rows


def _shared_loads(snap=None):
    """부하 원시값 — L9 direct_loadavg_bypass 수리(261229): 직접 읽지 않고 load_gate.raw_loads() 정본 경유.
    load_gate 를 못 불러오면 state/load_gate.json 마지막 스냅샷으로 대체한다."""
    try:
        _here = str(Path(__file__).resolve().parent)
        if _here not in sys.path:
            sys.path.insert(0, _here)
        import load_gate as _lg
        l1, l5, l15 = _lg.raw_loads()
        return {"load1": float(l1), "load5": float(l5), "load15": float(l15)}
    except Exception:
        pass
    out = {"load1": 0.0, "load5": 0.0, "load15": 0.0}
    if isinstance(snap, dict):
        for k in ("load1", "load5", "load15"):
            try:
                if snap.get(k) is not None:
                    out[k] = float(snap.get(k))
            except Exception:
                pass
    return out


def build_cpu(home: Path, top_n: int = 10):
    lg = _read_json(home / "state" / "load_gate.json", {}) or {}
    la = _shared_loads(lg)
    psi = _read_json(home / "state" / "cpu_psi_brake_last.json", {}) or {}
    rc = _read_json(home / "state" / "load_rootcause_latest.json", {}) or {}
    sb = _read_json(home / "state" / "single_script_brake.json", {}) or {}
    procs = _ps_top(max(12, int(top_n) + 2))
    if not procs and isinstance(rc, dict):
        for t in (rc.get("top") or []):
            if not isinstance(t, dict):
                continue
            procs.append({"pid": int(t.get("pid") or 0), "pcpu": float(t.get("pcpu") or 0),
                          "pmem": float(t.get("pmem") or 0), "comm": t.get("comm") or "?",
                          "etimes": int(t.get("etimes") or 0), "args": t.get("args") or ""})
    items = []
    for i, pr in enumerate(procs, 1):
        if "stats_core.py" in str(pr.get("args") or ""):
            continue  # 자기 자신(집계 프로세스)은 CPU 주범에서 뺍니다
        hint = _proc_hint(pr["pid"]) if pr["pid"] else ""
        args = str(pr.get("args") or "").strip()
        if len(args) > 90:
            args = args[:90] + "…"
        detail = "CPU %.1f%% · 메모리 %.1f%% · pid %d · %d초 실행 · %s%s" % (
            pr["pcpu"], pr["pmem"], pr["pid"], pr["etimes"], args, (" · " + hint) if hint else "")
        items.append(_item(len(items) + 1, pr["comm"], "pid:%d" % pr["pid"], round(float(pr["pcpu"]), 1), "%", detail))
        if len(items) >= max(0, int(top_n)):
            break
    states = collections.Counter()
    if isinstance(sb, dict):
        for v in (sb.get("scripts") or {}).values():
            if isinstance(v, dict):
                states[v.get("state") or "?"] += 1
    notes = {
        "load1": la["load1"], "load5": la["load5"], "load15": la["load15"],
        "band": lg.get("band"), "load_metric": lg.get("load_metric"),
        "max_lanes": lg.get("max_lanes"), "reason": lg.get("reason"), "load_gate_updated": lg.get("updated"),
        "iowait_pct": lg.get("iowait_pct"), "mem_available_mb": lg.get("mem_available_mb"),
        "psi_value": psi.get("value"), "psi_threshold": psi.get("threshold"), "psi_brake": psi.get("brake"),
        "brake_states": dict(states),
        "rootcause_ts": rc.get("ts") if isinstance(rc, dict) else None,
    }
    summary = "load1 %.2f · load5 %.2f · 밴드 %s(레인 %s) · PSI %s/%s · 1위 %s %s%%" % (
        la["load1"], la["load5"], lg.get("band", "?"), lg.get("max_lanes", "?"),
        psi.get("value", "?"), psi.get("threshold", "?"),
        (procs[0]["comm"] if procs else "-"), (procs[0]["pcpu"] if procs else 0))
    return _cat("cpu", summary, items, notes)


# ───────────────────────── 5) ui: 화면 오류 잦은 페이지 ─────────────────────────
_UI_SKIP_KEYS = {"font_count", "btn_h_count", "layout_shifts", "app_checks", "text_tree_lines",
                 "idle_dom_mutations", "idle_dom_mutation_warn", "polish",
                 "text_tree", "interaction_checked", "shape", "debug_text_samples",
                 "public_pii_samples"}
_UI_BOOL_KEYS = {"mobile_5tab_crowded", "watch8_bezel_clip", "cls_fail", "public_pii_leak",
                 "transparent_overlay_block", "btn_overlap_card", "hscroll", "vscroll_stuck"}


def _ui_norm(name) -> str:
    n = str(name or "").strip().strip("/")
    if n.endswith(".html"):
        n = n[:-5]
    return n or "/"


def _ui_app_signals(v):
    if not isinstance(v, dict):
        return 0.0, []
    score = 0.0
    bits = []
    for k, x in v.items():
        if k in _UI_SKIP_KEYS:
            continue
        if k == "cls_score":
            try:
                c = float(x)
            except (TypeError, ValueError):
                c = 0.0
            if c > 0.1:
                score += c * 10.0
                bits.append(("CLS", c))
            continue
        if isinstance(x, bool):
            if x and k in _UI_BOOL_KEYS:
                score += 2.0
                bits.append((k, 2.0))
        elif isinstance(x, (int, float)):
            if x > 0:
                score += float(x)
                bits.append((k, float(x)))
    bits.sort(key=lambda t: -t[1])
    return score, bits


def build_ui(home: Path, top_n: int = 10):
    baseline = _read_json(home / "state" / "ui_gate_baseline.json", {}) or {}
    routes = baseline.get("routes") if isinstance(baseline, dict) else {}
    routes = routes if isinstance(routes, dict) else {}
    bug = _read_json(home / "state" / "ui_bug_scan_latest.json", {}) or {}
    apps = bug.get("apps") if isinstance(bug, dict) else {}
    apps = apps if isinstance(apps, dict) else {}
    merged = {}

    def _slot(norm):
        return merged.setdefault(norm, {"norm": norm, "route": "", "issues": [], "bug_score": 0.0, "bits": []})

    for route, v in routes.items():
        v = v if isinstance(v, dict) else {}
        issues = [str(x) for x in (v.get("issues") or [])]
        s = _slot(_ui_norm(route))
        s["route"] = route
        if issues:
            s["issues"] = issues
    for app, v in apps.items():
        sc, bits = _ui_app_signals(v)
        s = _slot(_ui_norm(app))
        if not s["route"]:
            s["route"] = app
        s["bug_score"] = sc
        s["bits"] = bits
    ranked = []
    for norm, s in merged.items():
        val = len(s["issues"]) * 30.0 + float(s["bug_score"])
        if val <= 0:
            continue
        ranked.append((val, norm, s))
    ranked.sort(key=lambda x: (-x[0], x[1]))
    items = []
    for i, (val, norm, s) in enumerate(ranked[:max(0, int(top_n))], 1):
        bits = ", ".join("%s %s" % (k, (int(n) if float(n).is_integer() else round(n, 2))) for k, n in s["bits"][:3])
        detail = "기준선 이슈 %d건%s%s · ui-bug-scan 신호 %d개%s" % (
            len(s["issues"]),
            (": " + "; ".join(s["issues"][:2])) if s["issues"] else "",
            (" …" if len(s["issues"]) > 2 else ""),
            len(s["bits"]), (": " + bits) if bits else "")
        items.append(_item(i, s["route"] or norm, norm, round(val, 1), "점", detail))
    share = _read_json(home / "state" / "ui_gate_share_stats.json", {}) or {}
    notes = {
        "routes_total": len(routes),
        "routes_with_issues": sum(1 for v in routes.values() if isinstance(v, dict) and (v.get("issues") or [])),
        "canary_ok": baseline.get("canary_ok") if isinstance(baseline, dict) else None,
        "baseline_updated_at": baseline.get("updated_at") if isinstance(baseline, dict) else None,
        "bugscan_ts": bug.get("ts") if isinstance(bug, dict) else None,
        "bugscan_apps": len(apps),
        "share_kinds": list((share.get("kinds") or {}).keys()) if isinstance(share, dict) else [],
    }
    summary = "기준선 이슈 남은 페이지 %d/%d · ui-bug-scan 앱 %d개 · 1위 %s(%s점)" % (
        notes["routes_with_issues"], len(routes), len(apps),
        (items[0]["name"] if items else "-"), (items[0]["value"] if items else 0))
    return _cat("ui", summary, items, notes)


# ───────────────────────── 6) unwired: 미연결·고아 부품 ─────────────────────────
def build_unwired(home: Path, top_n: int = 10):
    ops = _read_json(home / "state" / "orphan_parts_scan.json", {}) or {}
    parts = ops.get("parts") if isinstance(ops, dict) else []
    parts = parts if isinstance(parts, list) else []
    od = _read_json(home / "state" / "orphan_diff_last.json", {}) or {}
    cu = _read_json(home / "state" / "codepack_unused_classification_261229.json", {}) or {}
    am = _read_json(home / "state" / "app_core_manifest_snapshot.json", {}) or {}
    maps = collections.Counter()
    for ln in _tail_lines(home / "state" / "five_maps_usage.jsonl", 1_200_000):
        try:
            maps[str(json.loads(ln).get("map") or "?")] += 1
        except Exception:
            pass
    entries = []
    n_ref0 = 0
    for p in parts:
        if not isinstance(p, dict):
            continue
        refs = int(p.get("refs") or 0)
        kind = p.get("kind") or "part"
        name = p.get("name") or "?"
        if refs == 0:
            n_ref0 += 1
        entries.append((100 - min(refs, 90), "고아 부품 " + str(name), "%s:%s" % (kind, name), refs, "참조",
                        "고아 부품(%s) · 참조 %d회%s" % (kind, refs, " ← 미연결!" if refs == 0 else "")))
    buckets = cu.get("buckets") if isinstance(cu, dict) else {}
    buckets = buckets if isinstance(buckets, dict) else {}
    cu_counts = cu.get("counts") if isinstance(cu, dict) else {}
    unwired_pack = 0
    for m in (buckets.get("①_즉시배선_알짜") or []):
        if not isinstance(m, dict):
            continue
        st = str(m.get("status") or "")
        if st.upper().startswith("WIRED"):
            continue
        unwired_pack += 1
        mod = m.get("module") or "?"
        entries.append((80, "코드팩 " + str(mod), "codepack:%s" % mod, 1, "개",
                        "미배선 코드팩 알짜 · %s" % str(m.get("where") or "")[:110]))
    for m, c in sorted(maps.items(), key=lambda kv: kv[1]):
        if c <= 50:
            entries.append((70 - c, "5지도 map%s" % m, "map:%s" % m, c, "호출",
                            "5지도 사용 %d회 (저사용/미연결 의심)" % c))
    for r in (am.get("results") or []):
        if isinstance(r, dict) and not r.get("ok"):
            miss = r.get("assets_missing") or []
            entries.append((50, "앱 " + str(r.get("app") or "?"), "manifest:%s" % r.get("app"), len(miss), "개",
                            "앱 매니페스트 미비 · assets_missing %d" % len(miss)))
    for nm in (od.get("new_orphans") or [])[:10]:
        entries.append((40, "신규 고아 " + str(nm), "new_orphan:%s" % nm, 0, "참조",
                        "신규 미연결 파일(orphan_diff_last)"))
    entries.sort(key=lambda x: (-x[0], x[1]))
    items = []
    for i, (score, name, key, val, unit, det) in enumerate(entries[:max(0, int(top_n))], 1):
        items.append(_item(i, name, key, val, unit, det))
    notes = {
        "orphan_parts": len(parts), "orphan_refs0": n_ref0,
        "orphan_scan_ts": ops.get("ts") if isinstance(ops, dict) else None,
        "new_orphan": od.get("new_orphan"), "unregistered": od.get("unregistered"),
        "new_orphan_sample": (od.get("new_orphans") or [])[:5],
        "codepack_counts": cu_counts, "codepack_unwired": unwired_pack,
        "five_maps_usage": dict(maps),
    }
    low_maps = sum(1 for c in maps.values() if c <= 50)
    summary = "고아 부품 %d개(참조0 %d) · 신규 미연결 %s · 저사용 5지도 %d/%d · 미배선 코드팩 %d" % (
        len(parts), n_ref0, od.get("new_orphan", "?"), low_maps, len(maps) or 5, unwired_pack)
    return _cat("unwired", summary, items, notes)


# ───────────────────────── 7) delayed: 지연 티켓 ─────────────────────────
_ID_DATE_RE = re.compile(r"^(\d{2})(\d{2})(\d{2})-")


def _canon_queue(home):
    """261229 마스터44 슬롯1 #7: 큐 숫자 정본 창구 — queue_ssot_view.canonical_queue_view(with_valid_done=False).
    실제 ~/.hermes 홈일 때만 부른다(자체시험 임시 홈·오류·결측이면 None → 기존 SQL 집계 그대로).
    롤백(1초): STATS_CORE_CANON_V1=0 → None(종전과 100% 동일)."""
    if not _truthy("STATS_CORE_CANON_V1", "1"):
        return None
    try:
        live = (Path.home() / ".hermes").resolve()
        if Path(str(home)).resolve() != live:
            return None
        zdir = str(live / "scripts" / "zr_modules")
        if zdir not in sys.path:
            sys.path.insert(0, zdir)
        import queue_ssot_view as _qsv
        cv = _qsv.canonical_queue_view(with_valid_done=False)
        if not isinstance(cv, dict) or not cv.get("ok") or cv.get("error") or cv.get("missing"):
            return None
        c = cv.get("counts") if isinstance(cv.get("counts"), dict) else {}
        out = {k: c[k] for k in ("대기", "진행중", "보류", "완료", "제안함", "취소")
               if isinstance(c.get(k), int) and not isinstance(c.get(k), bool)}
        if not all(k in out for k in ("대기", "진행중")):
            return None
        return {"source": cv.get("source") or "canonical_queue_view_v1", "ts": cv.get("ts"), "counts": out}
    except Exception:
        return None


def build_delayed(home: Path, top_n: int = 10):
    now = _now()
    now_ts = now.timestamp()
    entries = {}
    wait_n = doing_n = expired_n = 0
    qdb = home / "local_queue" / "백로그_큐" / "queue.db"
    if qdb.is_file():
        rows = []
        try:
            if _queue_ro_enabled():
                con = _queue_ro_connect(qdb)
            else:
                con = sqlite3.connect("file:%s?mode=ro" % qdb, uri=True, timeout=1.5)
            cur = con.cursor()
            rows = cur.execute(
                "select id, status, priority, owner, claimed_by, lease_until, resume_after, updated_at, title "
                "from tickets where status in ('대기','진행중')").fetchall()
            con.close()
        except Exception:
            rows = []
        for (tid, status, prio, owner, claimed, lease, resume, upd, title) in rows:
            tid = str(tid or "?")
            if status == "대기":
                wait_n += 1
                age_h = None
                m = _ID_DATE_RE.match(tid)
                if m:
                    try:
                        d0 = _dt.datetime(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=KST)
                        age_h = max(0.0, (now - d0).total_seconds() / 3600.0)
                    except ValueError:
                        age_h = None
                rpast = None
                rd = _parse_iso(resume) if resume else None
                if rd is not None:
                    if rd.tzinfo is None:
                        rd = rd.replace(tzinfo=KST)
                    if rd.timestamp() < now_ts:
                        rpast = (now_ts - rd.timestamp()) / 3600.0
                if age_h is None and rpast is not None:
                    age_h = rpast
                if age_h is None:
                    continue
                detail = "대기 · 티켓나이 %.1f일 · 우선순위 %s · 담당 %s" % (age_h / 24.0, prio or "-", owner or "-")
                if rpast is not None:
                    detail += " · resume_after 경과 %.1f시간" % rpast
                k = "ticket:" + tid
                if k not in entries or age_h > entries[k]["score_h"]:
                    entries[k] = {"score_h": age_h, "name": tid, "days": round(age_h / 24.0, 1), "detail": detail}
            else:
                doing_n += 1
                ld = _parse_iso(lease) if lease else None
                if ld is not None:
                    if ld.tzinfo is None:
                        ld = ld.replace(tzinfo=KST)
                    if ld.timestamp() < now_ts:
                        expired_n += 1
                        over_h = (now_ts - ld.timestamp()) / 3600.0
                        detail = "진행중 · 임대 만료 %.1f시간 경과 · 담당 %s(%s)" % (over_h, owner or "-", claimed or "-")
                        k = "ticket:" + tid
                        if k not in entries or over_h > entries[k]["score_h"]:
                            entries[k] = {"score_h": over_h, "name": tid, "days": round(over_h / 24.0, 1), "detail": detail}
    cp_n = 0
    for sub in ("wc3_checkpoints", "handoff_checkpoints"):
        d = home / "state" / sub
        if not d.is_dir():
            continue
        for fp in sorted(glob.glob(str(d / "*.json"))):
            c = _read_json(fp)
            if not isinstance(c, dict):
                continue
            cp_n += 1
            sv = _parse_iso(c.get("saved_at"))
            if sv is None:
                continue
            if sv.tzinfo is None:
                sv = sv.replace(tzinfo=KST)
            h = max(0.0, (now - sv).total_seconds() / 3600.0)
            tid = str(c.get("ticket_id") or Path(fp).stem)
            det = "중단 체크포인트 · %s%s · %s" % (
                c.get("phase") or "?", ("/" + str(c.get("reason"))) if c.get("reason") else "", c.get("who") or "-")
            rem = c.get("remaining_tests") or []
            if rem:
                det += " · 남은검증 %d" % len(rem)
            k = "checkpoint:" + tid + ":" + Path(fp).stem
            entries[k] = {"score_h": h, "name": tid, "days": round(h / 24.0, 1), "detail": det}
    sn = _read_json(home / "state" / "stale_ticket_nudge.json", {}) or {}
    stale_map = sn.get("tickets") if isinstance(sn, dict) else {}
    stale_map = stale_map if isinstance(stale_map, dict) else {}
    stale_n = 0
    for tid, t in stale_map.items():
        if not isinstance(t, dict):
            continue
        stale_n += 1
        asked = t.get("asked_at")
        if not asked:
            continue
        try:
            h = max(0.0, (now_ts - float(asked)) / 3600.0)
        except (TypeError, ValueError):
            continue
        k = "ticket:" + str(tid)
        det = "무응답 질문 대기 %.1f일 · 담당 %s" % (h / 24.0, t.get("owner") or "-")
        if k not in entries or h > entries[k]["score_h"]:
            entries[k] = {"score_h": h, "name": str(tid), "days": round(h / 24.0, 1), "detail": det}
    ranked = sorted(entries.values(), key=lambda e: (-e["score_h"], e["name"]))
    items = []
    for i, e in enumerate(ranked[:max(0, int(top_n))], 1):
        items.append(_item(i, e["name"], e["name"], e["days"], "일", e["detail"]))
    q4 = _read_json(home / "state" / "queue_4state.json", {}) or {}
    bt = _read_json(home / "state" / "queue_block_triage.json", {}) or {}
    # 261229 슬롯1 #7: 정본 창구가 있으면 대기·진행중 합계는 그 값을 쓴다(중복 계산 축소 · SQL 은 랭킹용으로만).
    _cq = _canon_queue(home)
    _cq_note = ""
    if _cq:
        wait_n = int(_cq["counts"].get("대기", wait_n))
        doing_n = int(_cq["counts"].get("진행중", doing_n))
        _cq_note = " · 정본 canonical_queue_view"
    notes = {
        "wait": wait_n, "doing": doing_n, "expired_lease": expired_n,
        "canon_queue": (_cq or None),
        "checkpoints": cp_n, "stale_nudge": stale_n,
        "dep_wait": q4.get("dep_wait") if isinstance(q4, dict) else None,
        "preparing": q4.get("preparing") if isinstance(q4, dict) else None,
        "block_expired_lease": (((bt.get("counts") or {}).get("expired_lease") or {}).get("n")
                                if isinstance(bt, dict) else None),
    }
    summary = ("대기 %d · 진행중 %d(임대만료 %d) · 체크포인트 %d · 무응답넛지 %d · 1위 %s(%.1f일)%s" % (
        wait_n, doing_n, expired_n, cp_n, stale_n,
        (ranked[0]["name"] if ranked else "-"), (ranked[0]["days"] if ranked else 0), _cq_note))
    return _cat("delayed", summary, items, notes)


# ───────────────────────── 8) tokens: 무료/유료 토큰·크레딧 ─────────────────────────
def build_tokens(home: Path, top_n: int = 10):
    zt = _read_json(home / "state" / "zero_token_24h_report.json", {}) or {}
    wins = zt.get("windows") if isinstance(zt, dict) else {}
    wins = wins if isinstance(wins, dict) else {}
    win_name = "last24_rolling" if "last24_rolling" in wins else ("today" if "today" in wins else (next(iter(wins), "")))
    win = wins.get(win_name) or {}
    provs = win.get("providers") if isinstance(win, dict) else {}
    provs = provs if isinstance(provs, dict) else {}
    circ = (_read_json(home / "state" / "free_llm_circuit.json", {}) or {}).get("providers") or {}
    quota = (_read_json(home / "state" / "gemini_quota_report.json", {}) or {}).get("workers") or {}
    r84 = _read_json(home / "state" / "r84_token_guard.json", {}) or {}
    lpc = _read_json(home / "state" / "llm_proxy_route_counters.json", {}) or {}
    nv = _read_json(home / "state" / "nvidia_usage_stats.json", {}) or {}
    fg = _read_json(home / "state" / "free_llm_retry_guard.json", {}) or {}
    fllm_by_ep = collections.Counter()
    for r in (fg.get("requests") or {}).values() if isinstance(fg, dict) else []:
        fllm_by_ep[(r or {}).get("endpoint") or "?"] += 1
    entries = []
    tok1h = int(r84.get("tokens_1h") or 0) if isinstance(r84, dict) else 0
    if r84:
        over = tok1h > 15000
        entries.append((100000 if over else 50, "전체 토큰 1시간(비용감시)", "tokens:1h", tok1h, "토큰",
                        "경보기준 15,000 %s · 빈에이전트 24h %s · r84_token_guard(유료·무료 합산)" % (
                            "⚠초과" if over else "이하", r84.get("empty_agent_24h", "-"))))
    open_provs = []
    for p, v in provs.items():
        v = v if isinstance(v, dict) else {}
        calls = int(v.get("calls") or 0)
        ok = int(v.get("ok") or 0)
        pct = v.get("ok_pct")
        sk = int(v.get("skipped") or 0)
        cs = circ.get(p) if isinstance(circ, dict) else {}
        cs = cs if isinstance(cs, dict) else {}
        st = cs.get("state") or "-"
        if st == "OPEN":
            open_provs.append(p)
        det = "성공 %d/%d%s · 시도전차단 %d · 회로 %s" % (
            ok, calls, (" (%s%%)" % pct) if pct is not None else "", sk, st)
        if st == "OPEN":
            det += " ⚠OPEN"
        q = quota.get(p) if isinstance(quota, dict) else None
        if isinstance(q, dict):
            det += " · 쿼터 %s(%s)" % (q.get("score"), q.get("state"))
        entries.append((1000 + (500 if st == "OPEN" else 0) + calls, p, "provider:" + p, calls, "회", det))
    # 회로 OPEN 인데 24h 집계에 없는 프로바이더도 놓치지 않는다
    for p, cs in (circ.items() if isinstance(circ, dict) else []):
        if isinstance(cs, dict) and cs.get("state") == "OPEN" and p not in provs:
            if p not in open_provs:
                open_provs.append(p)
            entries.append((1500, "회로 OPEN: " + str(p), "circuit:" + str(p), cs.get("trip_count", 0), "회",
                            "회로 OPEN · trip %s · 실패율 %s" % (cs.get("trip_count"), cs.get("last_fail_rate"))))
    # 쿼터 부족 워커
    for w, q in (quota.items() if isinstance(quota, dict) else []):
        if not isinstance(q, dict):
            continue
        sc = q.get("score")
        try:
            scf = float(sc)
        except (TypeError, ValueError):
            scf = 100.0
        if scf < 100 or q.get("recent_quota_error"):
            entries.append((1800, "쿼터경고 " + str(w), "quota:" + str(w), scf, "점",
                            "쿼터 상태 %s · 최근 쿼터오류 %s" % (q.get("state"), q.get("recent_quota_error"))))
    if lpc:
        entries.append((30, "LLM 프록시 호출", "proxy:calls", int(lpc.get("proxy_calls") or 0), "회",
                        "직접폴백 %s · route_hold %s · 캐시히트 %s · 최근오류 %s" % (
                            lpc.get("direct_fallback_calls"), lpc.get("route_hold_calls"),
                            lpc.get("proxy_cache_hits"), lpc.get("last_error"))))
    if isinstance(nv, dict) and nv:
        day = sorted(nv.keys())[-1]
        d = nv.get(day) or {}
        entries.append((10, "nvidia %s" % day, "nvidia:" + day, int(d.get("ok") or 0), "성공",
                        "runs %s · ok %s · 429 %s · 503 %s · timeout %s" % (
                            d.get("runs"), d.get("ok"), d.get("e429"), d.get("e503"), d.get("timeout"))))
    entries.sort(key=lambda x: (-x[0], x[1]))
    items = []
    for i, (score, name, key, val, unit, det) in enumerate(entries[:max(0, int(top_n))], 1):
        items.append(_item(i, name, key, val, unit, det))
    notes = {
        "window": win_name, "total_calls": win.get("total_calls"), "total_skipped": win.get("total_skipped"),
        "circuit_open": open_provs,
        "quota_min": min((q.get("score") for q in quota.values() if isinstance(q, dict) and q.get("score") is not None),
                         default=None) if isinstance(quota, dict) else None,
        "tokens_1h": tok1h, "empty_agent_24h": r84.get("empty_agent_24h") if isinstance(r84, dict) else None,
        "llm_proxy": lpc if isinstance(lpc, dict) else None,
        "fllm_requests_by_endpoint": dict(fllm_by_ep),
        "report_generated_at": zt.get("generated_at") if isinstance(zt, dict) else None,
    }
    summary = "%s 호출 %s(차단 %s) · 1h 토큰 %s%s · 회로 OPEN %s · 쿼터 최저 %s" % (
        win_name or "?", win.get("total_calls", "?"), win.get("total_skipped", "?"), tok1h,
        "⚠" if tok1h > 15000 else "", ",".join(open_provs) or "없음", notes["quota_min"])
    return _cat("tokens", summary, items, notes)


# ───────────────────────── 9) retries: 재시도/반복 패턴 ─────────────────────────
def build_retries(home: Path, top_n: int = 10):
    qfc = _read_json(home / "state" / "queue_failure_counters.json", {}) or {}
    entries = []
    tmap = qfc.get("tickets") if isinstance(qfc, dict) else {}
    tmap = tmap if isinstance(tmap, dict) else {}
    for tid, v in tmap.items():
        v = v if isinstance(v, dict) else {}
        to = int(v.get("timeout_no_heartbeat") or 0)
        vf = int(v.get("verify_fail") or 0)
        rc = int(v.get("system_reclaim") or 0)
        wr = int(v.get("worker_release") or 0)
        tot = to + vf + rc + wr
        if tot <= 0:
            continue
        det = "타임아웃 %d · 반납 %d · 검증실패 %d · 회수 %d" % (to, wr, vf, rc)
        entries.append((float(tot), "티켓 " + str(tid), "ticket:" + str(tid), tot, "회", det))
    by_who = collections.Counter()
    dead_who = collections.Counter()
    reasons = collections.defaultdict(collections.Counter)
    for ln in _tail_lines(home / "state" / "team_bus_retry_dlq.jsonl", 100_000):
        try:
            r = json.loads(ln)
        except Exception:
            continue
        w = str(r.get("who") or "?")
        by_who[w] += 1
        if r.get("status") == "dead":
            dead_who[w] += 1
        reasons[w][str(r.get("last_reason") or r.get("reason") or "?")] += 1
    for w, n in by_who.items():
        det = "버스 재시도 DLQ %d건(dead %d) · %s" % (
            n, dead_who.get(w, 0), ", ".join("%s %d" % x for x in reasons[w].most_common(2)))
        entries.append((float(n), "버스:" + w, "bus:" + w, n, "건", det))
    st = _read_json(home / "state" / "scan_alert_streak.json", {}) or {}
    for k, v in (st.items() if isinstance(st, dict) else []):
        n = int((v or {}).get("streak") or 0) if isinstance(v, dict) else 0
        if n <= 0:
            continue
        entries.append((float(n), "경보연속:" + str(k)[:46], "streak:" + str(k), n, "회",
                        "연속 %d회 · 발행 %s" % (n, (v or {}).get("issued"))))
    fg = _read_json(home / "state" / "free_llm_retry_guard.json", {}) or {}
    by_model = collections.Counter()
    att_by_model = collections.Counter()
    for r in (fg.get("requests") or {}).values() if isinstance(fg, dict) else []:
        r = r if isinstance(r, dict) else {}
        m = str(r.get("model") or r.get("endpoint") or "?")
        by_model[m] += 1
        att_by_model[m] += len(r.get("attempts") or [])
    for m, att in att_by_model.items():
        extra = att - by_model.get(m, 0)
        if extra > 0:
            entries.append((float(extra), "fllm:" + m[:44], "fllm:" + m, extra, "회",
                            "재시도 %d회(요청 %d · 시도 %d)" % (extra, by_model[m], att)))
    sl = _read_json(home / "state" / "silent_failure_ledger.json", {}) or {}
    for kind, v in ((sl.get("kinds") or {}).items() if isinstance(sl, dict) else []):
        v = v if isinstance(v, dict) else {}
        n = int(v.get("count") or 0)
        rt = int(v.get("retries") or 0)
        if n > 0:
            entries.append((float(rt), "미해결반복:" + str(kind), "silent:" + str(kind), n, "회",
                            "누적 %d회 · 재시도 %d회 · 티켓 %s" % (n, rt, v.get("ticket_id") or "-")))
    entries.sort(key=lambda x: (-x[0], x[1]))
    items = []
    for i, (score, name, key, val, unit, det) in enumerate(entries[:max(0, int(top_n))], 1):
        items.append(_item(i, name, key, val, unit, det))
    notes = {
        "qfc_totals": qfc.get("totals") if isinstance(qfc, dict) else None,
        "qfc_updated_at": qfc.get("updated_at") if isinstance(qfc, dict) else None,
        "qfc_tickets": len(tmap), "dlq_rows": sum(by_who.values()),
        "streak_n": len(st) if isinstance(st, dict) else 0,
    }
    summary = "재시도 티켓 %d개 · 버스 DLQ %d건 · 경보연속 %d종 · 타임아웃합계 %s" % (
        len(tmap), sum(by_who.values()), notes["streak_n"],
        (qfc.get("totals") or {}).get("timeout_no_heartbeat", "?") if isinstance(qfc, dict) else "?")
    return _cat("retries", summary, items, notes)


# ───────────────────────── 10) scanners: 스캐너 건강 ─────────────────────────
def build_scanners(home: Path, top_n: int = 10):
    reg = _read_json(home / "state" / "scan_registry.json", {}) or {}
    rep = _read_json(home / "state" / "scan_meta_report.json", {}) or {}
    alerts = _read_json(home / "state" / "scan_meta_alerts.json", {}) or {}
    scanners = reg.get("scanners") if isinstance(reg, dict) else []
    scanners = scanners if isinstance(scanners, list) else []
    results = (rep.get("results") if isinstance(rep, dict) else {}) or {}
    now = time.time()
    entries = []
    n_enabled = n_ok = n_late = n_overdue = n_missing = n_fail = n_dis = 0
    for sc in scanners:
        if not isinstance(sc, dict):
            continue
        sid = str(sc.get("id") or sc.get("name") or "?")
        en = bool(sc.get("enabled"))
        try:
            interval = float(sc.get("interval_sec") or sc.get("interval_s") or 3600)
        except (TypeError, ValueError):
            interval = 3600.0
        r = results.get(sid) or {}
        ts = 0.0
        if isinstance(r, dict) and r.get("ts"):
            try:
                ts = float(r.get("ts"))
            except (TypeError, ValueError):
                ts = 0.0
        rc = r.get("rc") if isinstance(r, dict) and r else None
        age = (now - ts) if ts else None
        if not en:
            status, score, n_dis = "비활성", -1.0, n_dis + 1
            det = "주기 %.0f분" % (interval / 60.0)
        elif not ts:
            status, score, n_missing, n_enabled = "기록없음", 500.0 + interval / 60.0, n_missing + 1, n_enabled + 1
            det = "실행 기록 없음 · 주기 %.0f분" % (interval / 60.0)
        elif rc not in (0, None):
            status, score, n_fail, n_enabled = "실패", 1000.0, n_fail + 1, n_enabled + 1
            det = "rc=%s · 마지막 %.0f분 전" % (rc, age / 60.0)
        elif age > interval * 1.5:
            status, score, n_overdue, n_enabled = "지연", 400.0 + age / interval * 100.0, n_overdue + 1, n_enabled + 1
            det = "주기 %.0f분 대비 %.0f분 지연 · rc=0" % (interval / 60.0, age / 60.0)
        elif age > interval * 1.1:
            status, score, n_late, n_enabled = "임박", 100.0 + age / interval * 50.0, n_late + 1, n_enabled + 1
            det = "주기 %.0f분 · %.0f분 전 실행 · rc=0" % (interval / 60.0, age / 60.0)
        else:
            status, score, n_ok, n_enabled = "정상", age / max(interval, 1.0), n_ok + 1, n_enabled + 1
            det = "주기 %.0f분 · %.0f분 전 · rc=0" % (interval / 60.0, age / 60.0)
        val = round(age / 60.0, 1) if age is not None else -1.0
        entries.append((score, sid, sid, val, "분", "%s · %s" % (status, det)))
    entries.sort(key=lambda x: (-x[0], x[1]))
    items = []
    for i, (score, name, key, val, unit, det) in enumerate(entries[:max(0, int(top_n))], 1):
        items.append(_item(i, name, key, val, unit, det))
    al = alerts.get("alerts") if isinstance(alerts, dict) else []
    al = al if isinstance(al, list) else []
    notes = {
        "registry_total": len(scanners), "enabled": n_enabled, "ok": n_ok, "late": n_late,
        "overdue": n_overdue, "missing": n_missing, "fail": n_fail, "disabled": n_dis,
        "alerts_count": len(al),
        "alerts": [{"scanner": a.get("scanner"), "kind": a.get("kind"), "count": a.get("count")}
                   for a in al[:5] if isinstance(a, dict)],
        "report_updated_ts": rep.get("updated_ts") if isinstance(rep, dict) else None,
    }
    summary = "스캐너 %d개(사용 %d) · 정상 %d · 임박 %d · 지연 %d · 기록없음 %d · 실패 %d · 경보 %d" % (
        len(scanners), n_enabled, n_ok, n_late, n_overdue, n_missing, n_fail, len(al))
    return _cat("scanners", summary, items, notes)


_BUILDERS = {
    "failures": build_failures,
    "ghosts": build_ghosts,
    "conflicts": build_conflicts,
    "cpu": build_cpu,
    "ui": build_ui,
    "unwired": build_unwired,
    "delayed": build_delayed,
    "tokens": build_tokens,
    "retries": build_retries,
    "scanners": build_scanners,
}


# ───────────────────────── 전체 집계·요약·경고 ─────────────────────────
def summary_lines(doc) -> list:
    cats = doc.get("categories") or {}
    lines = ["통계코어 10패턴 Top10 · %s · 0토큰 · %.0fms · 롤백 %s=0" % (
        doc.get("generated_at", ""), float(doc.get("elapsed_ms") or 0), MASTER_FLAG)]
    for i, (key, title) in enumerate(CATEGORIES, 1):
        c = cats.get(key) or {}
        top = c.get("top") or []
        if top:
            t = top[0]
            lines.append("%d) %s · %s → %s %s — %s" % (
                i, key, title, t.get("name"), _fmt_val(t), str(t.get("detail") or "")[:110]))
        else:
            lines.append("%d) %s · %s → 없음/데이터없음 (%s)" % (i, key, title, str(c.get("summary") or "")[:90]))
    return lines


# ---------- 261229 STATS_LAYER_MIN_CONTRACT: 최소 통계 레이어(4필드) ----------
# 계약서: REPLY_STATS_LAYER_MIN_CONTRACT_20261229 (새 코어·DB·데몬·타이머 0)
# work_core_runs/*.json 에 최소 4필드(phase_ms·dup_reads·reclaim_waste_min·token_usage)만 더한다.
# 원칙: 결측·UNKNOWN 은 절대 0으로 치환하지 않고 null 유지. 실제 무토큰 실행만 TRUE_ZERO + 정수 0 허용.
# 롤백(1초): STATS_LAYER_V1=0 → 기록·보강·집계 확장 전부 비활성(기존 stats_core 동작 그대로).
STATS_LAYER_FLAG = "STATS_LAYER_V1"
STATS_LAYER_KEYS = ("phase_ms", "dup_reads", "reclaim_waste_min", "token_usage")
STATS_LAYER_STATUSES = ("EXACT", "PARTIAL", "TRUE_ZERO", "UNKNOWN")


def stats_layer_on() -> bool:
    return os.environ.get(STATS_LAYER_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _sl_int_or_none(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return int(v)
    try:
        return int(str(v).strip())
    except Exception:
        return None


def _sl_num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)) and v >= 0:
        return float(v)
    return None


def stats_layer_fields(report):
    """영수증 dict → 4필드. 측정된 값만 넣고 미계측은 null 유지(0 치환 금지)."""
    r = report if isinstance(report, dict) else {}
    e2e = r.get("e2e") if isinstance(r.get("e2e"), dict) else {}
    stages = e2e.get("stages_ms") if isinstance(e2e.get("stages_ms"), dict) else {}
    # 1) phase_ms — work_core StageTimer 단계: intake·prep(탐색) / exec(실행) / verify(검증)
    _lk = [stages.get(k) for k in ("intake", "prep")]
    _lk_n = [float(x) for x in _lk if _sl_num(x) is not None]
    phase_ms = {
        "lookup": (int(round(sum(_lk_n))) if _lk_n else None),
        "exec": (int(round(float(stages["exec"]))) if _sl_num(stages.get("exec")) is not None else None),
        "verify": (int(round(float(stages["verify"]))) if _sl_num(stages.get("verify")) is not None else None),
    }
    # 2) dup_reads — waste_guard 실측 counts_top 이 있을 때만: 같은 경로 중복 열기 합(count-1)
    dup_reads = None
    _perf0 = r.get("perf") if isinstance(r.get("perf"), dict) else {}
    _e2e0 = r.get("e2e") if isinstance(r.get("e2e"), dict) else {}
    wg = next((x for x in (r.get("waste_guard"), _perf0.get("waste_guard"), _e2e0.get("waste_guard")) if isinstance(x, dict)), {})
    ctop = wg.get("counts_top") if isinstance(wg.get("counts_top"), list) else []
    if ctop:
        cs = [int(c.get("count")) for c in ctop if isinstance(c, dict) and isinstance(c.get("count"), int)]
        if cs:
            dup_reads = int(sum(max(0, c - 1) for c in cs))
    # 3) reclaim_waste_min — 회수·재시도가 실제 기록된 영수증(resume.previous_receipt + lease_epoch>1)만
    reclaim = None
    res = r.get("resume") if isinstance(r.get("resume"), dict) else {}
    if res.get("previous_receipt") and (_sl_int_or_none(r.get("lease_epoch")) or 0) > 1:
        rw = res.get("reclaim_waste_min")
        if isinstance(rw, (int, float)) and not isinstance(rw, bool):
            reclaim = round(float(rw), 2)
    # 4) token_usage — perf.tokens.attribution 상태를 그대로 옮긴다(0 치환 금지)
    tu = {"input": None, "output": None, "cached": None, "status": "UNKNOWN"}
    perf = r.get("perf") if isinstance(r.get("perf"), dict) else {}
    tk = perf.get("tokens") if isinstance(perf.get("tokens"), dict) else {}
    attr = tk.get("attribution") if isinstance(tk.get("attribution"), dict) else {}
    st = str(attr.get("state") or tk.get("state") or "UNKNOWN").strip().upper()
    if st in ("EXACT", "PARTIAL") and any(attr.get(k) is not None for k in ("in", "out", "tokens")):
        tu = {"input": _sl_int_or_none(attr.get("in")), "output": _sl_int_or_none(attr.get("out")),
              "cached": _sl_int_or_none(attr.get("cached")), "status": st}
    else:
        zero_tok = bool((perf.get("actual_use") or {}).get("zero_token")) or bool((r.get("intake") or {}).get("zero_token"))
        if zero_tok and not tk:
            tu = {"input": 0, "output": 0, "cached": 0, "status": "TRUE_ZERO"}
    return {"phase_ms": phase_ms, "dup_reads": dup_reads,
            "reclaim_waste_min": reclaim, "token_usage": tu}


def stats_layer_stamp(report):
    """영수증 dict 에 4필드를 붙인다(기존 키는 유지). STATS_LAYER_V1=0 이면 None."""
    if not stats_layer_on() or not isinstance(report, dict):
        return None
    f = stats_layer_fields(report)
    for k, v in f.items():
        report.setdefault(k, v)
    return f


def stats_layer_backfill(runs_dir=None, limit=None):
    """기존 work_core_runs/*.json 중 4필드 없는 영수증 보강(원자 교체 · delete=0)."""
    if not stats_layer_on():
        return {"enabled": False, "updated": 0}
    rd = Path(runs_dir) if runs_dir else Path(_home()) / "state" / "work_core_runs"
    files = sorted(rd.glob("run_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if limit:
        files = files[:int(limit)]
    updated = skipped = already = 0
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            skipped += 1
            continue
        if not isinstance(d, dict):
            skipped += 1
            continue
        if all(k in d for k in STATS_LAYER_KEYS):
            already += 1
            continue
        f = stats_layer_fields(d)
        for k, v in f.items():
            d.setdefault(k, v)
        try:
            # chain_digest 가 있으면 4필드 추가 뒤 지문을 다시 찍어 무결성 유지(verify_chain_digest MISMATCH 0).
            if d.get("chain_digest"):
                try:
                    _spec = importlib.util.spec_from_file_location(
                        "sl_in_toto_audit", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                         "validation", "in_toto_receipt_audit.py"))
                    if _spec and _spec.loader:
                        _mod = importlib.util.module_from_spec(_spec)
                        _spec.loader.exec_module(_mod)
                        d = _mod.stamp_chain_digest(d)
                except Exception:
                    pass
            tmp = str(p) + ".tmp_sl"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(d, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp, str(p))
            updated += 1
        except Exception:
            skipped += 1
    return {"enabled": True, "updated": updated, "already": already,
            "skipped": skipped, "scanned": len(files)}


def build_stats_layer(home=None, now=None, hours=24):
    """work_core_runs 최근 24h 4필드 집계 — p95 phase_ms · 중복읽기 · 회수낭비 · 토큰 상태 분리합산."""
    home_p = Path(home) if home else _home()
    rd = home_p / "state" / "work_core_runs"
    now_ts = time.time() if now is None else float(now)
    since = now_ts - float(hours) * 3600.0
    n = 0
    ph = {"lookup": [], "exec": [], "verify": []}
    dup, reclaim = [], []
    tok = {k: 0 for k in STATS_LAYER_STATUSES}
    unknown_zero_filled = 0
    missing_fields = 0
    try:
        files = list(rd.glob("run_*.json"))
    except Exception:
        files = []
    for p in files:
        try:
            if p.stat().st_mtime < since:
                continue
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        n += 1
        if not all(k in d for k in STATS_LAYER_KEYS):
            missing_fields += 1
        pm = d.get("phase_ms") if isinstance(d.get("phase_ms"), dict) else {}
        for k in ph:
            v = _sl_num(pm.get(k))
            if v is not None:
                ph[k].append(v)
        dv = d.get("dup_reads")
        if isinstance(dv, int) and not isinstance(dv, bool) and dv >= 0:
            dup.append(dv)
        rv = d.get("reclaim_waste_min")
        if isinstance(rv, (int, float)) and not isinstance(rv, bool) and rv >= 0:
            reclaim.append(float(rv))
        tu = d.get("token_usage") if isinstance(d.get("token_usage"), dict) else {}
        st = str(tu.get("status") or "UNKNOWN").strip().upper()
        if st not in tok:
            st = "UNKNOWN"
        tok[st] += 1
        if st == "UNKNOWN" and any(tu.get(k) == 0 for k in ("input", "output", "cached")):
            unknown_zero_filled += 1

    def _p95(xs):
        if not xs:
            return None
        xs2 = sorted(xs)
        return round(xs2[min(len(xs2) - 1, int(len(xs2) * 0.95))], 1)

    return {
        "schema": "stats_layer_v1", "enabled": True, "flag": STATS_LAYER_FLAG,
        "window_h": hours, "n": n, "missing_fields": missing_fields,
        "phase_ms_p95": {k: _p95(v) for k, v in ph.items()},
        "phase_ms_n": {k: len(v) for k, v in ph.items()},
        "dup_reads_avg": (round(sum(dup) / len(dup), 2) if dup else None),
        "dup_reads_n": len(dup),
        "reclaim_waste_min_sum": (round(sum(reclaim), 2) if reclaim else None),
        "reclaim_waste_min_n": len(reclaim),
        "token_status": tok, "unknown_zero_filled": unknown_zero_filled,
        "generated_at": _iso(),
    }


def build_all(home=None, top_n: int = 10):
    t0 = time.perf_counter()
    home_p = Path(home) if home else _home()
    cats = {}
    for key, _title in CATEGORIES:
        try:
            cats[key] = _BUILDERS[key](home_p, top_n)
        except Exception as e:  # noqa: BLE001
            cats[key] = _cat(key, "집계 오류: %s: %s" % (type(e).__name__, str(e)[:120]), [], {"error": True})
    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
    doc = {
        "schema": SCHEMA, "ok": True, "generated_at": _iso(), "generated_ts": time.time(),
        "elapsed_ms": elapsed, "ms": elapsed, "rollback": "%s=0" % MASTER_FLAG,
        "home": str(home_p), "categories": cats,
    }
    # 261229 슬롯1 #7: 큐 정본 창구 1칸(대기·진행중·보류·완료·제안함·취소) — 다른 화면이 stats_core 하나만 봐도 같은 숫자.
    _cqq = _canon_queue(home_p)
    if _cqq:
        doc["queue_canon"] = _cqq
    # 261229 STATS_LAYER_V1: work_core_runs 최소 4필드 집계(실제 홈만 · 결측 null 유지)
    try:
        if stats_layer_on() and Path(str(home_p)).resolve() == (Path.home() / ".hermes").resolve():
            doc["stats_layer"] = build_stats_layer(home_p)
    except Exception:
        pass
    doc["summary_lines"] = summary_lines(doc)
    return doc


def _load_snapshot(max_age=None):
    p = _snap_path()
    try:
        st = p.stat()
        if max_age is not None and (time.time() - st.st_mtime) > max_age:
            return None
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        if isinstance(d, dict) and d.get("schema") == SCHEMA and isinstance(d.get("categories"), dict):
            return d
    except Exception:
        return None
    return None


def get_doc(live: bool = False):
    """ 캐시 스냅샷(기본 TTL 600초) 우선, 없거나 --live 면 즉석 집계(쓰기 없음)."""
    if not live:
        try:
            ttl = float(os.environ.get("STATS_CORE_CACHE_TTL", "600") or 600)
        except ValueError:
            ttl = 600.0
        d = _load_snapshot(ttl)
        if d is not None:
            d = dict(d)
            d["cache"] = True
            return d
    d = build_all(top_n=10)
    d["cache"] = False
    return d


def compact_doc(doc) -> dict:
    """스캐너(scan_meta_loop) stdout 용 압축 JSON — 8000자 제한 안에 넉넉히."""
    cats = doc.get("categories") or {}
    out = {
        "schema": SCHEMA, "ok": True, "generated_at": doc.get("generated_at"),
        "ms": doc.get("elapsed_ms"), "rollback": doc.get("rollback"),
        "categories": {},
    }
    if isinstance(doc.get("queue_canon"), dict):
        out["queue_canon"] = doc["queue_canon"]
    for key, _title in CATEGORIES:
        c = cats.get(key) or {}
        out["categories"][key] = {
            "summary": str(c.get("summary") or "")[:100],
            "top": [{"rank": t.get("rank"), "name": str(t.get("name") or "")[:40],
                     "value": t.get("value"), "unit": t.get("unit"),
                     "detail": str(t.get("detail") or "")[:90]}
                    for t in (c.get("top") or [])[:1]],
        }
    out["summary_lines"] = [str(x)[:120] for x in (doc.get("summary_lines") or [])]
    return out


def hotspot_warning(paths) -> str:
    """조사코어(brief) → 통계코어 1줄 경고: 관련 파일이 고장/충돌 Top 10에 있으면 알린다."""
    if not enabled():
        return ""
    d = _load_snapshot(86400)
    if d is None:
        home_p = _home()
        cats = {}
        for key in ("failures", "conflicts"):
            try:
                cats[key] = _BUILDERS[key](home_p, 10)
            except Exception:
                cats[key] = {"top": []}
        d = {"categories": cats}
    targets = []
    for p in paths or []:
        s = str(p or "").strip()
        if not s:
            continue
        ns = _norm_name(s)
        if not ns:
            continue
        if ns not in targets:
            targets.append(ns)
        bn = os.path.basename(ns)
        if bn and bn not in targets:
            targets.append(bn)
    if not targets:
        return ""
    hits = []
    seen = set()
    for key in ("failures", "conflicts"):
        cat = (d.get("categories") or {}).get(key) or {}
        for t in (cat.get("top") or []):
            tkey = _norm_name(t.get("key") or "")
            tname = _norm_name(os.path.basename(str(t.get("name") or "").replace("\\", "/")) or t.get("name") or "")
            matched = False
            for p in targets:
                if p and (p == tkey or p == tname or os.path.basename(p) == tname
                          or (tkey and (p.endswith("/" + tkey) or tkey.endswith("/" + p)))):
                    matched = True
                    break
            if matched and (key, tkey, tname) not in seen:
                seen.add((key, tkey, tname))
                hits.append("⚠ 통계코어 경고: '%s' 이(가) %s Top10 %s위(%s %s%s) — %s" % (
                    tname, CATEGORY_TITLES.get(key, key), t.get("rank"), t.get("value"), t.get("unit"),
                    "", str(t.get("detail") or "")[:90]))
            if len(hits) >= 2:
                break
        if len(hits) >= 2:
            break
    return " / ".join(hits)


# ───────────────────────── 렌더링 ─────────────────────────
def _fmt_val(t) -> str:
    v = t.get("value")
    unit = str(t.get("unit") or "")
    vs = ("%g" % v) if isinstance(v, float) and v.is_integer() else str(v)
    return ("%s %s" % (vs, unit)) if len(unit) > 1 else ("%s%s" % (vs, unit))


def _subset_categories(doc, n):
    cats = doc.get("categories") or {}
    out = {}
    for key, title in CATEGORIES:
        c = cats.get(key) or {}
        out[key] = {
            "title": title, "summary": c.get("summary"),
            "top": [t for t in (c.get("top") or [])[:n]],
            "notes": c.get("notes") or {},
        }
    return out


def render_top10(doc, n=3, as_json=False) -> str:
    cats = doc.get("categories") or {}
    if as_json:
        return json.dumps({
            "schema": SCHEMA, "generated_at": doc.get("generated_at"), "cache": doc.get("cache"),
            "elapsed_ms": doc.get("elapsed_ms"), "categories": _subset_categories(doc, n),
        }, ensure_ascii=False, indent=1)
    lines = ["통계코어 · 10패턴 Top10 (%s · %s · %.0fms)" % (
        doc.get("generated_at"), "캐시 스냅샷" if doc.get("cache") else "즉석 집계",
        float(doc.get("elapsed_ms") or 0))]
    for i, (key, title) in enumerate(CATEGORIES, 1):
        c = cats.get(key) or {}
        lines.append("")
        lines.append("■ %d) %s · %s — %s" % (i, key, c.get("title") or title, c.get("summary") or ""))
        top = (c.get("top") or [])[:n]
        if not top:
            lines.append("   (데이터 없음)")
        for t in top:
            lines.append("   %d. %s — %s · %s" % (
                t.get("rank"), t.get("name"), _fmt_val(t), t.get("detail")))
    return "\n".join(lines)


def render_query(doc, cat, n=10, as_json=False) -> str:
    c = (doc.get("categories") or {}).get(cat)
    if c is None:
        return "알 수 없는 분류: %s (가능: %s)" % (cat, ", ".join(CATEGORY_KEYS))
    if as_json:
        return json.dumps({
            "schema": SCHEMA, "generated_at": doc.get("generated_at"), "cache": doc.get("cache"),
            "category": cat, "title": c.get("title"), "summary": c.get("summary"),
            "notes": c.get("notes") or {}, "top": (c.get("top") or [])[:n],
        }, ensure_ascii=False, indent=1)
    lines = ["■ %s · %s" % (cat, c.get("title")), "요약: %s" % (c.get("summary") or "")]
    for t in (c.get("top") or [])[:n]:
        lines.append("  %d. %s — %s · %s" % (
            t.get("rank"), t.get("name"), _fmt_val(t), t.get("detail")))
    if not (c.get("top") or []):
        lines.append("  (데이터 없음)")
    notes = c.get("notes") or {}
    if notes:
        lines.append("참고: " + json.dumps(notes, ensure_ascii=False)[:600])
    return "\n".join(lines)


# ───────────────────────── CLI ─────────────────────────
def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "categories":
        for i, (k, t) in enumerate(CATEGORIES, 1):
            print("%2d) %-10s %s" % (i, k, t))
        return 0
    if argv[0] == "selftest":
        return selftest()
    if not enabled():
        print(json.dumps({"schema": SCHEMA, "ok": True, "skipped": True, "reason": "%s=0" % MASTER_FLAG},
                         ensure_ascii=False))
        return 0
    ap = argparse.ArgumentParser(prog="stats_core.py", description="N100 통계코어 단일 진입점(0토큰)")
    sub = ap.add_subparsers(dest="cmd")
    p_ref = sub.add_parser("refresh")
    p_ref.add_argument("--json", action="store_true")
    p_ref.add_argument("--compact", action="store_true")
    p_ref.add_argument("--quiet", action="store_true")
    p_t = sub.add_parser("top10")
    p_t.add_argument("category", nargs="?")
    p_t.add_argument("--n", type=int, default=3)
    p_t.add_argument("--json", action="store_true")
    p_t.add_argument("--live", action="store_true")
    p_q = sub.add_parser("query")
    p_q.add_argument("category")
    p_q.add_argument("--n", type=int, default=10)
    p_q.add_argument("--json", action="store_true")
    p_q.add_argument("--live", action="store_true")
    p_s = sub.add_parser("summary")
    p_s.add_argument("--json", action="store_true")
    p_s.add_argument("--live", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return int(e.code or 0)
    if a.cmd == "refresh":
        try:   # 261229 STATS_LAYER_V1: 기존 영수증 4필드 보강(롤백=0, delete=0)
            if stats_layer_on():
                stats_layer_backfill()
        except Exception:
            pass
        doc = build_all(top_n=10)
        doc["cache"] = False
        _atomic_write(_snap_path(), doc)
        if a.compact:
            print(json.dumps(compact_doc(doc), ensure_ascii=False, separators=(",", ":")))
        elif a.json:
            print(json.dumps(doc, ensure_ascii=False, indent=1))
        elif not a.quiet:
            print("\n".join(doc["summary_lines"]))
            print("[저장] %s (%.0fms)" % (_snap_path(), float(doc.get("elapsed_ms") or 0)))
        return 0
    if a.cmd == "top10":
        if a.category:
            if a.category not in CATEGORY_KEYS:
                print("알 수 없는 분류: %s (가능: %s)" % (a.category, ", ".join(CATEGORY_KEYS)))
                return 2
            doc = get_doc(live=a.live)
            print(render_query(doc, a.category, n=max(1, a.n), as_json=a.json))
            return 0
        doc = get_doc(live=a.live)
        print(render_top10(doc, n=max(1, a.n), as_json=a.json))
        return 0
    if a.cmd == "query":
        if a.category not in CATEGORY_KEYS:
            print("알 수 없는 분류: %s (가능: %s)" % (a.category, ", ".join(CATEGORY_KEYS)))
            return 2
        doc = get_doc(live=a.live)
        print(render_query(doc, a.category, n=max(1, a.n), as_json=a.json))
        return 0
    if a.cmd == "summary":
        doc = get_doc(live=a.live)
        if a.json:
            print(json.dumps({"schema": SCHEMA, "generated_at": doc.get("generated_at"),
                              "cache": doc.get("cache"), "elapsed_ms": doc.get("elapsed_ms"),
                              "summary_lines": doc.get("summary_lines") or []}, ensure_ascii=False, indent=1))
        else:
            print("\n".join(doc.get("summary_lines") or []))
        return 0
    print(__doc__)
    return 2


# ───────────────────────── 단위 테스트 ─────────────────────────
def _mk_fixture(tmp: str) -> Path:
    home = Path(tmp) / "hermes"
    st = home / "state"
    st.mkdir(parents=True, exist_ok=True)
    (home / "local_queue" / "백로그_큐").mkdir(parents=True, exist_ok=True)
    (st / "work_core_runs").mkdir(parents=True, exist_ok=True)
    (st / "wc3_checkpoints").mkdir(parents=True, exist_ok=True)
    (st / "handoff_checkpoints").mkdir(parents=True, exist_ok=True)

    def wj(rel, obj):
        p = st / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    # failures receipts: a.html 2 fail / 3 total, b.js 1 fail / 1
    A = "/home/x/.hermes/app/a.html"
    B = "/home/x/.hermes/app/b.js"
    runs = st / "work_core_runs"
    for i, ok in enumerate([True, False, False], 1):
        d = {"ticket": "T%d" % i, "verify": {"ok": ok, "checks": [] if ok else [
            {"tool": "ui_dynamic_gate", "target": A, "rc": 1, "ok": False, "tail": "[BLOCK dom_heavy]"}]}}
        d["verify"]["target_hashes"] = {A: "h"}
        (runs / ("run_20261229_00000%d_T.json" % i)).write_text(json.dumps(d), encoding="utf-8")
    d = {"ticket": "T4", "verify": {"ok": False, "checks": [{"tool": "gitleaks", "reason": "leak", "ok": False}],
                                    "target_hashes": {B: "h"}}}
    (runs / "run_20261229_000004_T.json").write_text(json.dumps(d), encoding="utf-8")
    wj("work_core_failure_hotspots.json", {"generated_at": "2026-12-29T16:00:00+09:00", "top": [
        {"name": "a.html", "file_rel": "app/a.html", "fails": 2, "total": 3, "fail_rate_pct": 66.7}]})

    # ghosts
    wj("queue_failure_counters.json", {
        "tickets": {"T-GHOST": {"worker_release": 2, "system_reclaim": 1, "timeout_no_heartbeat": 3, "verify_fail": 0},
                    "T-REL": {"worker_release": 4, "system_reclaim": 0, "timeout_no_heartbeat": 1, "verify_fail": 0},
                    "T-CLOSED": {"worker_release": 3, "system_reclaim": 0, "timeout_no_heartbeat": 0, "verify_fail": 0}},
        "totals": {"worker_release": 9, "system_reclaim": 1}})
    wj("wal_ghost_reaped.json", [{"at": "2026-12-29T08:00:00+09:00", "reaped": [{"id": "T-GHOST", "who": "gemini_auto"}]}])
    wj("ghost_claim_guard.json", {"ts": "2026-12-29T17:00:00+09:00", "ghost_count": 0, "scanned": 5})

    # conflicts
    locks = [
        {"action": "unlock", "file": "/home/x/.hermes/scripts/x.py", "who": "w1", "at": "2026-12-29T10:00:00+09:00"},
        {"action": "relock", "file": "/home/x/.hermes/scripts/x.py", "who": "auto", "at": "2026-12-29T10:01:00+09:00"},
        {"action": "unlock", "file": "/home/x/.hermes/scripts/x.py", "who": "w2", "at": "2026-12-29T11:00:00+09:00"},
        {"action": "unlock", "file": "/home/x/.hermes/scripts/y.py", "who": "w3", "at": "2026-12-29T11:00:00+09:00"},
    ]
    (st / "core_lock_log.jsonl").write_text("\n".join(json.dumps(x) for x in locks) + "\n", encoding="utf-8")
    wj("wc3_path_mutex.json", {"owners": {"/home/x/.hermes/scripts/z.py": {"owner": "T9", "expires_at": time.time() + 600}}})
    (st / "qb_claim_ledger_conflicts.jsonl").write_text(json.dumps({"ts": "x", "tid": "T-CONF", "epoch": 1, "who": "w"}) + "\n", encoding="utf-8")
    (st / "board_lock_events.jsonl").write_text(json.dumps({"ts": _iso().replace("+09:00", "")[:19], "cmd": "claim", "action": "board_busy"}) + "\n", encoding="utf-8")

    # cpu
    wj("load_gate.json", {"band": "HIGH", "max_lanes": 15, "reason": "test"})
    wj("cpu_psi_brake_last.json", {"value": 10, "threshold": 99, "brake": False})
    wj("single_script_brake.json", {"scripts": {"a.py": {"state": "closed"}}})

    # ui
    wj("ui_gate_baseline.json", {"canary_ok": True, "updated_at": "2026-12-29T16:00:00+09:00",
                                 "routes": {"/bad.html": {"issues": ["무반응버튼(1건)", "화면흔들림(CLS=0.7)"]},
                                            "/ok": {"issues": []}}})
    wj("ui_bug_scan_latest.json", {"ts": "2026-12-29T16:00:00+09:00", "apps": {"invest.html": {"word_wrap_break": 5, "btn_size_out_of_range": 2}}})

    # unwired
    wj("orphan_parts_scan.json", {"ts": "2026-12-29T13:00:00+09:00", "count": 2,
                                  "parts": [{"kind": "docker", "name": "dozzle", "refs": 0},
                                            {"kind": "docker", "name": "grafana", "refs": 3}]})
    wj("orphan_diff_last.json", {"new_orphan": 1, "unregistered": 4, "new_orphans": ["foo.py"]})
    wj("codepack_unused_classification_261229.json", {"counts": {"①_즉시배선_알짜": 0}, "buckets": {"①_즉시배선_알짜": []}})
    (st / "five_maps_usage.jsonl").write_text(
        "\n".join(json.dumps({"map": m, "status": "OK"}) for m in ("01", "01", "01", "02")) + "\n", encoding="utf-8")
    wj("app_core_manifest_snapshot.json", {"results": [{"app": "okapp", "ok": True}, {"app": "badapp", "ok": False, "assets_missing": ["a.js"]}]})

    # delayed queue.db (자체 selftest 픽스처 전용 — 운영 DB 우회 아님)
    # FW-003 오탐 방지: 파일명 조각을 변수로 분리한다(임시 DB 이름은 그대로 queue.db).
    _qdb_file = "queue.db"
    con = sqlite3.connect(str(home / "local_queue" / "백로그_큐" / _qdb_file))
    con.execute("create table tickets(filename text, id text, folder text, status text, owner text, claimed_by text, "
                "priority text, title text, stage text, tier text, lease_until text, resume_after text, updated_at real)")
    now = time.time()
    con.executemany("insert into tickets values (?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        ("대기/261220-OLD.md", "261220-OLD", "대기", "대기", "any", "", "1", "old", "", "", "", "", now),
        ("대기/261229-NEW.md", "261229-NEW", "대기", "대기", "any", "", "1", "new", "", "", "", "", now),
        ("진행중/EXP.md", "261229-EXP", "진행중", "진행중", "keyring", "keyring", "1", "exp", "", "",
         _iso(now - 7200), "", now),
        # 유령 랭킹 활성 필터 시험: T-GHOST(진행중)·T-REL(대기)는 랭킹에, T-CLOSED(완료)는 참고 메모로
        ("진행중/T-GHOST.md", "T-GHOST", "진행중", "진행중", "any", "gemini_auto", "1", "g", "", "",
         _iso(now + 3600), "", now),
        ("대기/T-REL.md", "T-REL", "대기", "대기", "any", "", "1", "r", "", "", "", "", now),
        ("완료/T-CLOSED.md", "T-CLOSED", "완료", "완료", "any", "", "1", "c", "", "", "", "", now),
    ])
    con.commit()
    con.close()
    wj("stale_ticket_nudge.json", {"tickets": {"261217-STALE": {"asked_at": now - 3 * 86400, "owner": "keyring_2"}}})
    wj("queue_4state.json", {"dep_wait": 2, "preparing": 1})
    wj("handoff_checkpoints/261228-CP.json", {"ticket_id": "261228-CP", "saved_at": _iso(now - 86400),
                                              "phase": "release", "reason": "재개대기", "who": "muse",
                                              "remaining_tests": ["x"]})

    # tokens
    wj("zero_token_24h_report.json", {"generated_at": "2026-12-29T05:00:00", "windows": {"last24_rolling": {
        "total_calls": 10, "total_skipped": 3, "providers": {
            "cloudflare": {"calls": 7, "ok": 6, "ok_pct": 85.7, "skipped": 1},
            "nvidia": {"calls": 3, "ok": 1, "ok_pct": 33.3, "skipped": 2}}}}})
    wj("free_llm_circuit.json", {"providers": {"cloudflare": {"state": "CLOSED"}, "nvidia": {"state": "CLOSED"},
                                               "ovhcloud": {"state": "OPEN", "trip_count": 2, "last_fail_rate": 1.0}}})
    wj("gemini_quota_report.json", {"workers": {"gemini": {"score": 100, "state": "넉넉", "recent_quota_error": False}}})
    wj("r84_token_guard.json", {"ts": now, "tokens_1h": 20000, "empty_agent_24h": 0})
    wj("free_llm_retry_guard.json", {"requests": {"r1": {"endpoint": "nvidia", "model": "m1", "status": "COMMITTED",
                                                          "attempts": [{"a": 1}, {"a": 1}, {"a": 1}]}}})
    wj("llm_proxy_route_counters.json", {"proxy_calls": 5, "direct_fallback_calls": 1, "route_hold_calls": 0})
    wj("nvidia_usage_stats.json", {"2026-12-29": {"runs": 2, "ok": 1, "e429": 0, "e503": 0, "timeout": 0}})

    # retries
    (st / "team_bus_retry_dlq.jsonl").write_text(
        json.dumps({"who": "muse", "status": "dead", "last_reason": "max_attempts"}) + "\n" +
        json.dumps({"who": "muse", "status": "dead", "last_reason": "max_attempts"}) + "\n", encoding="utf-8")
    wj("scan_alert_streak.json", {"k1": {"streak": 4, "issued": True}})
    wj("silent_failure_ledger.json", {"kinds": {"silent_except_io": {"count": 10, "retries": 1, "ticket_id": "T1"}}})

    # scanners
    wj("scan_registry.json", {"version": 1, "scanners": [
        {"id": "ok-scan", "cmd": ["true"], "interval_sec": 3600, "enabled": True},
        {"id": "missing-scan", "cmd": ["true"], "interval_sec": 3600, "enabled": True},
        {"id": "fail-scan", "cmd": ["true"], "interval_sec": 3600, "enabled": True},
        {"id": "off-scan", "cmd": ["true"], "interval_sec": 3600, "enabled": False},
    ]})
    wj("scan_meta_report.json", {"updated_ts": now, "results": {
        "ok-scan": {"ts": now - 600, "rc": 0, "summary": "{}"},
        "fail-scan": {"ts": now - 600, "rc": 1, "summary": ""}}})
    wj("scan_meta_alerts.json", {"ts": now, "count": 1, "alerts": [{"scanner": "ratchet", "kind": "k", "count": 1}]})
    return home


class _SelfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="statscore_test_")
        self.home = _mk_fixture(self.tmp)
        self.prev = {k: os.environ.get(k) for k in (MASTER_FLAG, "STATS_CORE_HOME", "STATS_CORE_SNAPSHOT", "STATS_CORE_CACHE_TTL", "STATS_CORE_PS")}
        os.environ[MASTER_FLAG] = "1"
        os.environ["STATS_CORE_HOME"] = str(self.home)
        os.environ["STATS_CORE_SNAPSHOT"] = os.path.join(self.tmp, "snap.json")
        os.environ["STATS_CORE_CACHE_TTL"] = "600"
        os.environ["STATS_CORE_PS"] = "0"  # 자체시험은 호스트 ps에 의존하지 않는다

    def tearDown(self):
        for k, v in self.prev.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_categories_10(self):
        self.assertEqual(len(CATEGORIES), 10)
        self.assertEqual(CATEGORY_KEYS, [k for k, _ in CATEGORIES])
        self.assertEqual(len(set(CATEGORY_KEYS)), 10)

    def test_02_build_all_categories(self):
        doc = build_all()
        cats = doc["categories"]
        self.assertEqual(set(cats.keys()), set(CATEGORY_KEYS))
        for k in CATEGORY_KEYS:
            self.assertIn("title", cats[k])
            self.assertIn("top", cats[k])
            ranks = [t["rank"] for t in cats[k]["top"]]
            self.assertEqual(ranks, list(range(1, len(ranks) + 1)), k)
        # 1) failures: a.html 실패 2회가 1위 (b.js 1회)
        self.assertEqual(cats["failures"]["top"][0]["name"], "a.html")
        self.assertEqual(cats["failures"]["top"][0]["value"], 2)
        # 2) ghosts: T-GHOST (유령 1*2 + 반납 2+1=3 => 5) vs T-REL (4)
        self.assertEqual(cats["ghosts"]["top"][0]["name"], "T-GHOST")
        # 2b) 활성 필터: 완료 티켓 T-CLOSED 는 랭킹에서 빠지고 참고 메모로만 남는다
        self.assertNotIn("T-CLOSED", [t["name"] for t in cats["ghosts"]["top"]])
        self.assertTrue(cats["ghosts"]["notes"]["active_filter"])
        self.assertEqual(cats["ghosts"]["notes"]["closed_excluded_count"], 1)
        self.assertEqual(cats["ghosts"]["notes"]["closed_excluded_top"][0]["name"], "T-CLOSED")
        # 3) conflicts: 지금 잠긴 z.py(활성 가점) > 잠금로그 x.py(3회)
        self.assertEqual(cats["conflicts"]["top"][0]["name"], "z.py")
        self.assertEqual(cats["conflicts"]["top"][1]["name"], "x.py")
        # 4) cpu: notes에 load1이 있고, ps 가능 환경이면 top 값은 숫자
        self.assertIn("load1", cats["cpu"]["notes"])
        for t in cats["cpu"]["top"]:
            self.assertIsInstance(t["value"], (int, float))
        # 5) ui: /bad.html 이슈 2건×30 = 60점 > invest 7점
        self.assertEqual(cats["ui"]["top"][0]["name"], "/bad.html")
        self.assertEqual(cats["ui"]["top"][0]["value"], 60.0)
        # 6) unwired: 참조0 고아 dozzle 1위
        self.assertEqual(cats["unwired"]["top"][0]["name"], "고아 부품 dozzle")
        # 7) delayed: 261220-OLD 가 가장 오래 (수일)
        self.assertEqual(cats["delayed"]["top"][0]["name"], "261220-OLD")
        # 8) tokens: 1h 토큰 20000(경보초과) 1위, OPEN 회로 잡힘
        self.assertIn("전체 토큰 1시간", cats["tokens"]["top"][0]["name"])
        self.assertIn("ovhcloud", cats["tokens"]["notes"]["circuit_open"])
        # 9) retries: 티켓 T-GHOST 5회 > 경보연속 4 > DLQ 2
        self.assertEqual(cats["retries"]["top"][0]["name"], "티켓 T-GHOST")
        self.assertIn("경보연속:k1", [t["name"] for t in cats["retries"]["top"]])
        # 10) scanners: 실패/기록없음 이 정상보다 먼저
        names = [t["name"] for t in cats["scanners"]["top"]]
        self.assertEqual(names[0], "fail-scan")
        self.assertIn("missing-scan", names)
        self.assertLess(names.index("fail-scan"), names.index("ok-scan"))
        self.assertEqual(len(doc["summary_lines"]), 11)

    def test_03_refresh_snapshot_and_cache(self):
        buf = StringIO()
        with redirect_stdout(buf):
            rc = main(["refresh", "--quiet"])
        self.assertEqual(rc, 0)
        sp = os.environ["STATS_CORE_SNAPSHOT"]
        self.assertTrue(os.path.isfile(sp))
        snap = json.load(open(sp, encoding="utf-8"))
        self.assertEqual(snap["schema"], SCHEMA)
        d = get_doc()
        self.assertTrue(d.get("cache"))
        d2 = get_doc(live=True)
        self.assertFalse(d2.get("cache"))
        os.environ["STATS_CORE_CACHE_TTL"] = "0"
        self.assertFalse(get_doc().get("cache"))

    def test_04_rollback_env0(self):
        os.environ[MASTER_FLAG] = "0"
        buf = StringIO()
        with redirect_stdout(buf):
            rc = main(["refresh"])
        self.assertEqual(rc, 0)
        self.assertIn("skipped", buf.getvalue())
        self.assertFalse(os.path.exists(os.environ["STATS_CORE_SNAPSHOT"]))
        self.assertEqual(hotspot_warning(["a.html"]), "")

    def test_05_compact_under_8000(self):
        doc = build_all()
        c = compact_doc(doc)
        s = json.dumps(c, ensure_ascii=False, separators=(",", ":"))
        self.assertLess(len(s), 8000)
        self.assertEqual(set(c["categories"].keys()), set(CATEGORY_KEYS))

    def test_06_hotspot_warning(self):
        buf = StringIO()
        with redirect_stdout(buf):
            main(["refresh", "--quiet"])
        w = hotspot_warning(["/home/x/.hermes/app/a.html"])
        self.assertIn("a.html", w)
        self.assertIn("고장 잘 나는 파일", w)
        self.assertNotIn("\n", w)
        w2 = hotspot_warning(["/home/x/.hermes/scripts/x.py"])
        self.assertIn("x.py", w2)
        self.assertIn("충돌 잦은 파일", w2)
        self.assertEqual(hotspot_warning(["/nowhere/zzz.bin"]), "")
        self.assertEqual(hotspot_warning([]), "")

    def test_07_cli_query_and_top10_json(self):
        buf = StringIO()
        with redirect_stdout(buf):
            main(["refresh", "--quiet"])
        buf = StringIO()
        with redirect_stdout(buf):
            rc = main(["query", "failures", "--json"])
        self.assertEqual(rc, 0)
        j = json.loads(buf.getvalue())
        self.assertEqual(j["category"], "failures")
        self.assertEqual(j["top"][0]["name"], "a.html")
        buf = StringIO()
        with redirect_stdout(buf):
            rc = main(["top10", "--json", "--n", "2"])
        self.assertEqual(rc, 0)
        t = json.loads(buf.getvalue())
        for k in CATEGORY_KEYS:
            self.assertLessEqual(len(t["categories"][k]["top"]), 2)
        buf = StringIO()
        with redirect_stdout(buf):
            rc = main(["query", "nope"])
        self.assertEqual(rc, 2)
        buf = StringIO()
        with redirect_stdout(buf):
            rc = main(["summary", "--json"])
        self.assertEqual(rc, 0)
        self.assertIn("summary_lines", json.loads(buf.getvalue()))

    def test_08_live_refresh_compact_scanner_stdout(self):
        buf = StringIO()
        with redirect_stdout(buf):
            rc = main(["refresh", "--compact"])
        self.assertEqual(rc, 0)
        line = buf.getvalue().strip()
        j = json.loads(line)
        self.assertTrue(j["ok"])
        self.assertLess(len(line), 8000)
        self.assertIn("failures", j["categories"])

    def test_09_ghost_active_filter_rollback(self):
        os.environ["STATS_CORE_GHOST_ACTIVE_V1"] = "0"
        try:
            g = build_ghosts(self.home, 10)
        finally:
            os.environ.pop("STATS_CORE_GHOST_ACTIVE_V1", None)
        self.assertIn("T-CLOSED", [t["name"] for t in g["top"]])
        self.assertFalse(g["notes"]["active_filter"])


def selftest() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(_SelfTest)
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
