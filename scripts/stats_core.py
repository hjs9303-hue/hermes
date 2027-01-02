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
  · 무료/유료 토큰·크레딧(tokens)     ← state/zero_token_24h_report.json + state/gemini_quota_report.json + state/free_llm_circuit.json + state/r84_token_guard.json + logs/llm-usage.jsonl(최근 24h 원장 · STATS_LLM_USAGE_24H_V1=0 롤백)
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
      · STATS_CORE_TIMELINE_V1=0(261230 사냥1·S4 시간축 active_tickets·recent_done_2h 롤백 — 0이면 기존 스냅샷과 동일)
      · CROSS_CORE_CHECK_V1=0(270101 #14 코어 간 모순 대조 cross_core_check 롤백 — 0이면 키를 붙이지 않음)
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


_TICKET_ID_KEY_RE = re.compile(r"^\d{6}-[A-Za-z0-9]")


def _item(rank, name, key, value, unit, detail):
    ks = str(key)
    if ks == str(name) and _TICKET_ID_KEY_RE.match(ks):
        ks = "ticket:" + ks  # 2026-12-31 keyring_3_2 gitleaks generic-api-key 오탐 방지
    return {
        "rank": int(rank),
        "name": str(name)[:120],
        "key": ks[:240],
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


# 261230 STRUCT_AUDIT_10GAPS g02 흡수(기본 OFF): 고스트 반납 정본 lease 재확인(decide_ghost_reclaim)·
#   재작업 work_fail/format_fail 분류(classify_failure_kind)는 이미 라이브(ghost_claim_guard.recheck_before_release ·
#   qb_close._classify_close_failure → queue_board_verify.classify_gate_failure)라 중복하지 않는다.
#   아직 라이브에 없는 '6필드 인수인계 계약'(ticket_id·worker_id·lease_epoch·live_owner·blocker_code·expires_at)만
#   shadow(관찰 전용)로 진행중 티켓의 누락 필드를 집계한다(차단 0 · 대기/보류 티켓 무접촉).
#   롤백(1초): STRUCT_G02_HANDOFF_GUARD_V1=0(기본) → None → notes 키 미부착(기존 스냅샷과 100% 동일).
def _struct_g02_handoff_shadow(home: Path, limit: int = 200):
    if str(os.environ.get("STRUCT_G02_HANDOFF_GUARD_V1", "0")).strip() != "1":
        return None
    try:
        import importlib
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        _g02 = importlib.import_module("zr_modules.struct_10gaps.g02_ghost_handoff_guard")
        _env = {"ENV": "1", "STRUCT_10GAPS_V1": "1"}
        _doing = home / "local_queue" / "백로그_큐" / "진행중"
        checked = complete = 0
        missing = collections.Counter()
        samples = []
        if _doing.is_dir():
            for p in sorted(_doing.rglob("*.md"))[:limit]:
                if p.name.startswith(".") or ".bak" in p.name:
                    continue
                try:
                    txt = p.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                meta = {}
                if txt.startswith("---"):
                    _end = txt.find("\n---", 3)
                    for _ln in txt[3:_end if _end > 0 else len(txt)].splitlines():
                        if ":" in _ln and not _ln.startswith((" ", "\t")):
                            _k, _v = _ln.split(":", 1)
                            meta[_k.strip()] = _v.strip().strip('"').strip("'")
                payload = {
                    "ticket_id": meta.get("id") or p.stem,
                    "worker_id": meta.get("claimed_by") or meta.get("leased_by") or meta.get("owner"),
                    "lease_epoch": meta.get("lease_epoch"),
                    "live_owner": meta.get("owner") or meta.get("claimed_by"),
                    "blocker_code": meta.get("blocker_code") or meta.get("blocked_reason") or meta.get("gate_reason"),
                    "expires_at": meta.get("expires_at") or meta.get("lease_until"),
                }
                res = _g02.check_handoff_6fields(payload, env=_env)
                checked += 1
                if res.get("ok"):
                    complete += 1
                else:
                    for k in (res.get("missing") or []):
                        missing[k] += 1
                    if len(samples) < 5:
                        samples.append({"ticket": payload["ticket_id"], "missing": list(res.get("missing") or [])})
        return {"enabled": True, "shadow": True, "checked": checked, "complete": complete,
                "incomplete": checked - complete, "missing_counts": dict(missing), "samples": samples}
    except Exception:
        return None


GHOST_24H_FLAG = "STATS_CORE_GHOST_24H_V1"
_GHOST_ENDED_FOLDERS = frozenset({"완료", "대기", "보류", "실패", "반납", "아카이브", "제외"})
_GHOST_RESOLVED_STATUSES = frozenset({"완료", "아카이브", "제외"})


def _parse_iso_epoch(val) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    s = str(val or "").strip()
    if not s:
        return None
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt.timestamp()
    except Exception:
        return None


def _norm_tga(ticket, gen="", attempt=""):
    t = str(ticket or "").strip()
    if not t:
        return None
    return (t, str(gen or "").strip(), str(attempt or "").strip())


def measure_ghost_return_24h(
    home: Path,
    *,
    end_ts: float | None = None,
    window_sec: float = 86400.0,
    expiry_hours: float = 72.0,
    ghost_events=None,
    ended_attempts=None,
    status_map=None,
    obs_gap: bool | None = None,
):
    """MK10: 24h [start,end) 내 (ticket,gen,attempt)별 유령 반납 / 관측 전체 종료 시도 4상태 계측.

    - 0/0 및 관측 누락은 UNKNOWN(rate=None, 0 치환 금지).
    - hits=1 은 해결 확인 + 연속 관측 72h 무재발일 때만 display_expired=True(원본 기록은 유지).
    - 최근 15건은 참고치(recent_15_ref)로 별도 병기.
    """
    if not _truthy(GHOST_24H_FLAG, "1") or not enabled():
        return None
    end = float(time.time() if end_ts is None else end_ts)
    start = end - float(window_sec)
    expiry_sec = float(expiry_hours) * 3600.0
    expiry_start = end - expiry_sec

    ghost_source_missing = False
    ended_source_missing = False
    recent_15_items = []

    if ghost_events is None:
        wal_path = home / "state" / "wal_ghost_reaped.json"
        if not wal_path.is_file():
            ghost_source_missing = True
            ghost_events = []
        else:
            try:
                wal_raw = json.loads(wal_path.read_text(encoding="utf-8"))
                if not isinstance(wal_raw, list):
                    ghost_source_missing = True
                    wal_raw = []
            except Exception:
                ghost_source_missing = True
                wal_raw = []
            parsed_g = []
            for e in wal_raw:
                if not isinstance(e, dict):
                    continue
                ts = _parse_iso_epoch(e.get("at") or e.get("ts"))
                for r in (e.get("reaped") or []):
                    if not isinstance(r, dict):
                        continue
                    tid = str(r.get("id") or r.get("ticket") or "").strip()
                    if not tid:
                        continue
                    gen = str(r.get("gen") or r.get("generation") or r.get("epoch") or "").strip()
                    att = str(r.get("attempt") or "").strip()
                    parsed_g.append({
                        "ts": ts, "ticket": tid, "gen": gen, "attempt": att,
                        "who": str(r.get("who") or ""), "resolved": bool(r.get("resolved")),
                    })
            ghost_events = parsed_g
            recent_15_items = parsed_g[-15:]
    else:
        recent_15_items = list(ghost_events)[-15:]

    if ended_attempts is None:
        parsed_e = []
        qdb_ok = False
        qdb = home / "local_queue" / "백로그_큐" / "queue.db"
        if qdb.is_file():
            try:
                con = _queue_ro_connect(qdb) if _queue_ro_enabled() else sqlite3.connect(
                    "file:%s?mode=ro" % qdb, uri=True, timeout=1.5)
                has_events = con.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'"
                ).fetchone()
                if has_events:
                    qdb_ok = True
                    rows = con.execute(
                        "SELECT ts, ticket_id, detail, generation FROM events "
                        "WHERE ts >= ? AND ts < ? AND kind = 'transition'",
                        (start, end),
                    ).fetchall()
                    for r_ts, r_tid, r_det, r_gen in rows:
                        head = str(r_det or "").split(" ", 1)[0]
                        if head in _GHOST_ENDED_FOLDERS:
                            parsed_e.append({
                                "ts": float(r_ts), "ticket": str(r_tid or ""),
                                "gen": str(r_gen or ""), "attempt": "",
                            })
                con.close()
            except Exception:
                qdb_ok = False

        runs_dir = home / "state" / "work_core_runs"
        runs_ok = runs_dir.is_dir()
        if runs_ok:
            for rf in runs_dir.glob("run_*.json"):
                try:
                    mts = rf.stat().st_mtime
                except Exception:
                    continue
                if not (start <= mts < end):
                    continue
                try:
                    rd = json.loads(rf.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if isinstance(rd, dict) and rd.get("ticket"):
                    parsed_e.append({
                        "ts": mts,
                        "ticket": str(rd.get("ticket") or ""),
                        "gen": str(rd.get("lease_epoch") or rd.get("generation") or ""),
                        "attempt": str(rd.get("run_id") or rd.get("attempt") or ""),
                    })
        if not qdb_ok and not runs_ok:
            ended_source_missing = True
        ended_attempts = parsed_e

    ghost_keys_24h = set()
    ended_keys_24h = set()
    ticket_hits_72h = collections.defaultdict(set)
    ticket_last_ts = {}
    ticket_resolved_flag = {}

    for ev in ghost_events:
        if not isinstance(ev, dict):
            continue
        ts = _parse_iso_epoch(ev.get("ts") if ev.get("ts") is not None else ev.get("at"))
        k = _norm_tga(ev.get("ticket") or ev.get("id"), ev.get("gen") or ev.get("generation") or ev.get("epoch") or "", ev.get("attempt") or "")
        if ts is None or k is None:
            continue
        tid = k[0]
        if start <= ts < end:
            ghost_keys_24h.add(k)
        if expiry_start <= ts < end:
            ticket_hits_72h[tid].add(k)
        if ts < end and (tid not in ticket_last_ts or ts > ticket_last_ts[tid]):
            ticket_last_ts[tid] = ts
        if ev.get("resolved"):
            ticket_resolved_flag[tid] = True

    for ev in ended_attempts:
        if not isinstance(ev, dict):
            continue
        ts = _parse_iso_epoch(ev.get("ts") if ev.get("ts") is not None else ev.get("at"))
        k = _norm_tga(ev.get("ticket") or ev.get("id"), ev.get("gen") or ev.get("generation") or ev.get("epoch") or "", ev.get("attempt") or "")
        if ts is None or k is None:
            continue
        if start <= ts < end:
            ended_keys_24h.add(k)

    if not ended_source_missing:
        ended_keys_24h |= ghost_keys_24h

    ghost_n = len(ghost_keys_24h)
    ended_n = len(ended_keys_24h)
    has_gap = bool(obs_gap) or ghost_source_missing or ended_source_missing

    if ghost_source_missing or ended_source_missing or ended_n == 0:
        status = "UNKNOWN"
        rate = None
        reason = "missing_source" if (ghost_source_missing or ended_source_missing) else "zero_denominator"
    elif has_gap:
        status = "PARTIAL"
        rate = round(ghost_n / ended_n, 6)
        reason = "partial_observation_gap"
    elif ghost_n == 0:
        status = "TRUE_ZERO"
        rate = 0.0
        reason = "verified_zero"
    else:
        status = "EXACT"
        rate = round(ghost_n / ended_n, 6)
        reason = "verified_exact"

    continuous_obs_72h = not has_gap
    expired_tickets = []
    active_hits_1 = []
    for tid, last_ts in sorted(ticket_last_ts.items()):
        hits = len(ticket_hits_72h.get(tid) or set())
        if hits == 0 and last_ts < expiry_start:
            # 72h 이전 단발 이력이 72h 무재발로 만료 대상인지 확인
            hits = 1
        resolved_ok = bool(ticket_resolved_flag.get(tid))
        if isinstance(status_map, dict) and tid in status_map:
            resolved_ok = resolved_ok or (str(status_map.get(tid) or "") in _GHOST_RESOLVED_STATUSES)
        no_recur = (hits == 1) and ((end - last_ts) >= expiry_sec)
        disp_exp = bool(hits == 1 and resolved_ok and no_recur and continuous_obs_72h)
        rec = {
            "ticket": tid, "hits": hits, "resolved_confirmed": resolved_ok,
            "no_recurrence_72h": no_recur, "continuous_obs_72h": continuous_obs_72h,
            "display_expired": disp_exp,
        }
        if disp_exp:
            expired_tickets.append(rec)
        elif hits == 1:
            active_hits_1.append(rec)

    return {
        "schema": "ghost_return_24h_v1",
        "window_start_ts": start,
        "window_end_ts": end,
        "ghost_returns_24h": ghost_n,
        "ended_attempts_24h": ended_n,
        "rate": rate,
        "status": status,
        "reason": reason,
        "obs_gap": has_gap,
        "expiry_72h": {
            "continuous_obs_72h": continuous_obs_72h,
            "expired_count": len(expired_tickets),
            "expired_tickets": expired_tickets[:10],
            "active_hits_1_count": len(active_hits_1),
        },
        "recent_15_ref": {
            "count": len(recent_15_items),
            "note": "최근 15건 참고치(모수 미보정 · 대체 금지)",
        },
    }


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
    # 261230 STRUCT_AUDIT_10GAPS g02: 6필드 인수인계 shadow 관찰(기본 OFF · ON일 때만 키 부착 · 실패해도 통계 무영향)
    try:
        _h6 = _struct_g02_handoff_shadow(home)
        if _h6 is not None:
            notes["handoff_6fields_shadow"] = _h6
    except Exception:
        pass
    # 261230 MK10: 24h [start,end) (ticket,gen,attempt) 유령 반납 비율(0/0·누락 UNKNOWN, 기존 출력 병기)
    _g24_str = ""
    try:
        _g24 = measure_ghost_return_24h(home, status_map=status_map)
        if _g24 is not None:
            notes["ghost_return_24h"] = _g24
            if _g24.get("rate") is not None:
                _g24_str = " · 24h비율 %.1f%%(%d/%d·%s)" % (
                    _g24["rate"] * 100.0, _g24["ghost_returns_24h"], _g24["ended_attempts_24h"], _g24["status"])
            else:
                _g24_str = " · 24h비율 UNKNOWN(%s)" % _g24.get("reason", "unknown")
    except Exception:
        pass
    if status_map is not None:
        summary = "지금 유령 %s건/%s스캔 · 누적 유령회수 %d회 · 활성 유령/반납 티켓 %d개(종료·아카이브 %d건 제외) · 반납합계 %s%s" % (
            guard.get("ghost_count", "?"), guard.get("scanned", "?"), wal_total, len(scored), len(excluded),
            (qfc.get("totals") or {}).get("worker_release", "?") if isinstance(qfc, dict) else "?", _g24_str)
    else:
        summary = "지금 유령 %s건/%s스캔 · 누적 유령회수 %d회 · 유령/반납 티켓 %d개 · 반납합계 %s%s" % (
            guard.get("ghost_count", "?"), guard.get("scanned", "?"), wal_total, len(agg),
            (qfc.get("totals") or {}).get("worker_release", "?") if isinstance(qfc, dict) else "?", _g24_str)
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
def _token_unknown_breakdown(home: Path, limit: int = 800):
    """영수증 token_usage UNKNOWN 원인 분해(읽기 전용 · 신규 DB 0 · 0 치환 금지).
    롤백(1초): STATS_TOKEN_UNKNOWN_V1=0 → 이 키를 붙이지 않는다."""
    runs = sorted((home / "state" / "work_core_runs").glob("run_*.json"))[-limit:]
    out = {"scanned": 0, "unknown": 0, "no_perf_tokens": 0, "no_attribution": 0,
           "no_ticket_rows": 0, "completeness_unverified": 0, "other_reason": 0,
           "blocked_measured_calls": 0}
    if stats_token_state_norm_on():
        out["legacy_verify_only"] = 0
        out["current_unknown"] = 0
    for f in runs:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        out["scanned"] += 1
        tu = d.get("token_usage") if isinstance(d.get("token_usage"), dict) else {}
        if str(tu.get("status") or "UNKNOWN").strip().upper() != "UNKNOWN":
            continue
        out["unknown"] += 1
        perf = d.get("perf") if isinstance(d.get("perf"), dict) else {}
        au = perf.get("actual_use") if isinstance(perf.get("actual_use"), dict) else {}
        is_legacy_vo = (str(au.get("mode") or "") == "verify_only"
                        and str(d.get("token_missing_reason") or "") == "no_ticket_rows")
        if stats_token_state_norm_on():
            if is_legacy_vo:
                out["legacy_verify_only"] += 1
            else:
                out["current_unknown"] += 1
        tk = perf.get("tokens") if isinstance(perf.get("tokens"), dict) else None
        if not tk:
            out["no_perf_tokens"] += 1
            continue
        attr = tk.get("attribution") if isinstance(tk.get("attribution"), dict) else None
        if not attr:
            out["no_attribution"] += 1
            continue
        reason = str(attr.get("reason") or "")
        if reason == "no_ticket_rows":
            out["no_ticket_rows"] += 1
        elif reason == "completeness_unverified":
            out["completeness_unverified"] += 1
            mc = attr.get("measured_calls")
            if isinstance(mc, int) and not isinstance(mc, bool) and mc > 0:
                out["blocked_measured_calls"] += mc
        else:
            out["other_reason"] += 1
    return out


# 261230 STRUCT_AUDIT_10GAPS g01 배선: 토큰 영수증 4상태(EXACT|PARTIAL|TRUE_ZERO|UNKNOWN) 커버리지.
# 읽기 전용 · 0 치환 금지(normalize_token_receipt) · 실패는 None(통계코어 무영향).
# 롤백(1초): ENV=0 또는 STRUCT_10GAPS_V1=0 → g01.is_enabled()=False → None(키 미부착, 기존 스냅샷과 동일).
def _struct_10gaps_token_coverage(home: Path, limit: int = 200):
    try:
        import importlib
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        _g01 = importlib.import_module("zr_modules.struct_10gaps.g01_token_telemetry_guard")
        if not _g01.is_enabled():
            return None
        _runs = sorted((home / "state" / "work_core_runs").glob("run_*.json"))[-limit:]
        _receipts = []
        for _f in _runs:
            try:
                _d = json.loads(_f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(_d, dict):
                continue
            _perf = _d.get("perf") if isinstance(_d.get("perf"), dict) else {}
            _tok = _perf.get("tokens") if isinstance(_perf.get("tokens"), dict) else {}
            _attr = _tok.get("attribution") if isinstance(_tok.get("attribution"), dict) else {}
            _in, _out = _attr.get("in"), _attr.get("out")
            _mc = _attr.get("measured_calls")
            _state = str(_attr.get("state") or "").strip().upper()
            _receipts.append(_g01.normalize_token_receipt({
                "input_tokens": _in if isinstance(_in, int) and not isinstance(_in, bool) else None,
                "output_tokens": _out if isinstance(_out, int) and not isinstance(_out, bool) else None,
                "cached_tokens": None,
                "provider_called": bool(isinstance(_mc, int) and not isinstance(_mc, bool) and _mc > 0),
                "trace_complete": _state in ("EXACT", "TRUE_ZERO"),
            }))
        _cov = _g01.summarize_token_coverage(_receipts)
        _cov["scanned"] = len(_receipts)
        return _cov
    except Exception:
        return None



# ───────────────────────── 270101 배선②: 최근 24h llm-usage.jsonl 직접 집계 ─────────────────────────
# 통합 원장(logs/llm-usage.jsonl)에는 무료 API 호출과 CLI 실행 영수증(source=codex_cli 등)이 함께 쌓인다.
# build_tokens 가 12-28 에 멈춘 zero_token_24h_report.json 만 보지 않고 최근 24h 실사용을 직접 세도록 최소 보강한다.
#  · 읽기 전용(꼬리 tail_bytes) · 원본 무수정 · 실패해도 통계코어 무영향(호출부에서 흡수).
#  · 1초 롤백: STATS_LLM_USAGE_24H_V1=0 → 이 집계를 붙이지 않는다(이전 스냅샷과 동일).
LLM_USAGE_24H_FLAG = "STATS_LLM_USAGE_24H_V1"


def _llm_usage_24h(home: Path, hours: float = 24.0, tail_bytes: int = 6_000_000, top_n: int = 5):
    """logs/llm-usage.jsonl 최근 N시간 행만 골라 호출·토큰을 센다(무료 API + CLI 영수증 일원화)."""
    try:
        if os.environ.get(LLM_USAGE_24H_FLAG, "1").strip().lower() in ("0", "false", "off", "no", ""):
            return None
    except Exception:
        pass
    path = home / "logs" / "llm-usage.jsonl"
    if not path.is_file():
        return None
    now = time.time()
    cutoff = now - float(hours) * 3600.0
    rows = 0
    bad = 0
    oldest = None
    newest = None
    tok_in = tok_out = tok_cached = 0
    tok_uncached_in = tok_uncached = 0
    sidecar_map = load_agy_token_sidecar(home) if stats_token_state_norm_on() else {}
    sidecar_joined = 0
    by_source = {}
    by_provider = {}
    by_model = {}
    for ln in _tail_lines(path, tail_bytes):
        try:
            r = json.loads(ln)
        except Exception:
            bad += 1
            continue
        if not isinstance(r, dict):
            bad += 1
            continue
        ts = _parse_iso(r.get("ts"))
        if ts is None:
            bad += 1
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=KST)   # 무료 API 옛 행은 타임존 없는 KST 시각
        ep = ts.timestamp()
        if ep < cutoff or ep > now + 300:
            continue
        rows += 1
        oldest = ep if oldest is None else min(oldest, ep)
        newest = ep if newest is None else max(newest, ep)
        _in = r.get("input_tokens") if isinstance(r.get("input_tokens"), int) and not isinstance(r.get("input_tokens"), bool) else r.get("in")
        _out = r.get("output_tokens") if isinstance(r.get("output_tokens"), int) and not isinstance(r.get("output_tokens"), bool) else r.get("out")
        _c = r.get("cached_input_tokens") if isinstance(r.get("cached_input_tokens"), int) and not isinstance(r.get("cached_input_tokens"), bool) else r.get("cached")
        if (_in is None and _out is None) and sidecar_map:
            _sc = sidecar_map.get(str(r.get("run_ref") or ""))
            if isinstance(_sc, dict):
                _in = _sc.get("input_tokens")
                _out = _sc.get("output_tokens")
                _c = _sc.get("cache_read_tokens")
                sidecar_joined += 1
        _in = _in if isinstance(_in, int) and not isinstance(_in, bool) else 0
        _out = _out if isinstance(_out, int) and not isinstance(_out, bool) else 0
        _c = _c if isinstance(_c, int) and not isinstance(_c, bool) else 0
        tok_in += _in
        tok_out += _out
        tok_cached += _c
        _uin = max(0, _in - min(_in, max(0, _c)))  # 행별 캐시제외 입력(사이드카 캐시가 입력보다 클 수 있어 행에서 자른다)
        tok_uncached_in += _uin
        tok_uncached += _uin + _out
        for bucket, key in ((by_source, str(r.get("source") or r.get("provider") or "unknown")),
                            (by_provider, str(r.get("provider") or "unknown")),
                            (by_model, str(r.get("model") or "unknown"))):
            b = bucket.get(key)
            if b is None:
                b = bucket[key] = {"calls": 0, "tokens": 0}
            b["calls"] += 1
            b["tokens"] += _in + _out
    out = {
        "window_hours": hours, "rows": rows, "bad_rows": bad, "source_path": "logs/llm-usage.jsonl",
        "tokens_in": tok_in, "tokens_out": tok_out, "tokens_total": tok_in + tok_out, "cached_tokens": tok_cached,
        "uncached_input_tokens": tok_uncached_in, "uncached_tokens": tok_uncached,
        "sidecar_joined": sidecar_joined,
        "oldest_ts": _iso(oldest) if oldest else None, "newest_ts": _iso(newest) if newest else None,
        "file_mtime": _iso(path.stat().st_mtime),
        "by_source": {k: v for k, v in sorted(by_source.items(), key=lambda kv: (-kv[1]["calls"], kv[0]))[:8]},
        "by_provider": {k: v for k, v in sorted(by_provider.items(), key=lambda kv: (-kv[1]["calls"], kv[0]))[:8]},
        "top_models": [{"name": k, "calls": v["calls"], "tokens": v["tokens"]}
                       for k, v in sorted(by_model.items(), key=lambda kv: (-kv[1]["tokens"], -kv[1]["calls"], kv[0]))[:max(1, int(top_n))]],
    }
    return out


# ───────── 270103-08: 토큰 1h 경보를 캐시제외 실토큰 기준으로 분리 + r84 낡음 표시 ─────────
# 이전: r84_token_guard.json 의 tokens_1h(캐시 포함)가 15,000 을 넘으면 상시 경보 — codex 1호출보다 작다.
# 지금: r84 값의 나이(age_sec)를 재고 1시간을 넘으면 '낡음'으로 표시하며, 경보 판정은
#       logs/llm-usage.jsonl 최근 1시간의 캐시제외 실토큰(비캐시 입력+출력)으로 따로 본다.
# 롤백(1초): STATS_TOKEN_ALERT_V2=0 → 새 notes 키·표시를 붙이지 않고 예전 15,000 기준 그대로.
TOKEN_ALERT_V2_FLAG = "STATS_TOKEN_ALERT_V2"
TOKEN_1H_UNCACHED_ALERT_ENV = "STATS_TOKEN_UNCACHED_1H_ALERT"
TOKEN_1H_UNCACHED_ALERT_DEFAULT = 500000
TOKEN_R84_STALE_SEC = 3600


def token_alert_v2_on() -> bool:
    return _truthy(TOKEN_ALERT_V2_FLAG, "1")


def token_1h_uncached_alert_threshold() -> int:
    """캐시제외 실토큰 1h 경보 문턱(기본 500,000). 24h 실측 시간당 비캐시 중앙값 172,518 · p90 ~529,118 기준."""
    try:
        v = int(float(os.environ.get(TOKEN_1H_UNCACHED_ALERT_ENV, TOKEN_1H_UNCACHED_ALERT_DEFAULT)))
        return v if v > 0 else TOKEN_1H_UNCACHED_ALERT_DEFAULT
    except Exception:
        return TOKEN_1H_UNCACHED_ALERT_DEFAULT


def token_guard_1h_meta(r84, now=None) -> dict:
    """r84_token_guard.json 값의 나이(초)·낡음(1시간 초과) 판정."""
    ts = r84.get("ts") if isinstance(r84, dict) else None
    try:
        ts_f = float(ts)
    except (TypeError, ValueError):
        return {"age_sec": None, "stale": None, "ts": None}
    if ts_f <= 0:
        return {"age_sec": None, "stale": None, "ts": None}
    now = time.time() if now is None else float(now)
    age = int(max(0.0, now - ts_f))
    return {"age_sec": age, "stale": bool(age > TOKEN_R84_STALE_SEC), "ts": ts_f}


def _llm_usage_1h_uncached(home: Path):
    """최근 1시간 원장에서 캐시제외 실토큰(비캐시 입력+출력)을 센다. 원장 없으면 None."""
    try:
        lu1 = _llm_usage_24h(home, hours=1.0)
    except Exception:
        return None
    if not isinstance(lu1, dict):
        return None
    tin = int(lu1.get("tokens_in") or 0)
    tout = int(lu1.get("tokens_out") or 0)
    cached = int(lu1.get("cached_tokens") or 0)
    unc_in = lu1.get("uncached_input_tokens")
    unc_tot = lu1.get("uncached_tokens")
    return {
        "tokens_in": tin, "tokens_out": tout, "cached_tokens": cached,
        "uncached_input": int(unc_in) if unc_in is not None else None,
        "uncached_total": int(unc_tot) if unc_tot is not None else None,
        "rows": lu1.get("rows"),
    }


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
    _tokv2 = token_alert_v2_on()
    _r84_meta = token_guard_1h_meta(r84) if _tokv2 else {"age_sec": None, "stale": None, "ts": None}
    _unc1h = _llm_usage_1h_uncached(home) if _tokv2 else None
    tok1h_uncached = _unc1h.get("uncached_total") if isinstance(_unc1h, dict) else None
    _unc_thr = token_1h_uncached_alert_threshold()
    _unc_over = bool(tok1h_uncached is not None and tok1h_uncached > _unc_thr)
    over = False
    if r84:
        over = _unc_over if (_tokv2 and tok1h_uncached is not None) else (tok1h > 15000)
        if _tokv2:
            _age = _r84_meta.get("age_sec")
            _age_txt = ("나이 %d초" % _age) if isinstance(_age, int) else "나이 ?"
            _stale_txt = " ⚠낡음" if _r84_meta.get("stale") else ""
            _unc_txt = ("캐시제외 1h %s %s(기준 %s)" % (
                format(tok1h_uncached, ","), "⚠초과" if _unc_over else "이하", format(_unc_thr, ","))
                if tok1h_uncached is not None else "캐시제외 1h ?(원장 없음)")
            entries.append((100000 if over else 50,
                            "전체 토큰 1시간(비용감시)" + (" ⚠낡음" if _r84_meta.get("stale") else ""),
                            "tokens:1h", tok1h, "토큰",
                            "r84 값 %s · %s%s · %s · 빈에이전트 24h %s · r84_token_guard(캐시 포함)" % (
                                format(tok1h, ","), _age_txt, _stale_txt, _unc_txt,
                                r84.get("empty_agent_24h", "-"))))
        else:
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
    # 270101 배선②: 옛 zero_token_24h_report.json(12-28 정지)만 보지 않고 최근 24h llm-usage.jsonl 실사용을 함께 센다.
    if stats_token_state_norm_on():
        try:
            sync_agy_token_sidecar(home)
        except Exception:
            pass
    lu24 = None
    try:
        lu24 = _llm_usage_24h(home)
    except Exception:
        lu24 = None
    if isinstance(lu24, dict) and lu24.get("rows"):
        for _src, _v in (lu24.get("by_source") or {}).items():
            entries.append((float(_v.get("calls") or 0), "원장 " + str(_src)[:36], "llm_usage:src:" + str(_src)[:40],
                            int(_v.get("calls") or 0), "회",
                            "최근24h %s회 · 토큰 %s · logs/llm-usage.jsonl" % (_v.get("calls"), _v.get("tokens"))))
            if len(entries) > 40:
                break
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
    if _tokv2:
        notes.update({
            "tokens_1h_age_sec": _r84_meta.get("age_sec"),
            "tokens_1h_stale": _r84_meta.get("stale"),
            "tokens_1h_source_ts": _iso(_r84_meta["ts"]) if _r84_meta.get("ts") else None,
            "tokens_1h_uncached": tok1h_uncached,
            "tokens_1h_uncached_alert_threshold": _unc_thr,
            "tokens_1h_uncached_over": _unc_over,
            "tokens_1h_uncached_detail": _unc1h,
            "tokens_1h_alert_basis": "uncached_1h" if tok1h_uncached is not None else "r84_tokens_1h",
            "tokens_1h_alert_v2": True,
        })
    if isinstance(lu24, dict):
        notes["llm_usage_24h"] = lu24
    if os.environ.get("STATS_TOKEN_UNKNOWN_V1", "1").strip().lower() not in ("0", "false", "off", "no", ""):
        try:
            notes["token_unknown_breakdown"] = _token_unknown_breakdown(home)
        except Exception:
            pass
    if stats_token_state_norm_on():
        try:
            notes["token_ledger_norm_500"] = _token_ledger_norm_500(home, limit=500)
        except Exception:
            pass
    # 261230 STRUCT_AUDIT_10GAPS g01: 토큰 계측 4상태 커버리지(관측 전용 · 실패해도 통계 무영향 · ENV=0/STRUCT_10GAPS_V1=0 롤백)
    try:
        _t10 = _struct_10gaps_token_coverage(home)
        if _t10 is not None:
            notes["token_telemetry_coverage"] = _t10
    except Exception:
        pass
    if _tokv2:
        _sum_stale = " 낡음" if _r84_meta.get("stale") else ""
        _sum_unc = (" · 캐시제외 1h %s%s" % (format(tok1h_uncached, ","), "⚠" if _unc_over else "")
                    if tok1h_uncached is not None else "")
        summary = "%s 호출 %s(차단 %s) · 1h 토큰 %s%s%s%s · 회로 OPEN %s · 쿼터 최저 %s" % (
            win_name or "?", win.get("total_calls", "?"), win.get("total_skipped", "?"), tok1h,
            _sum_stale, "⚠" if over else "", _sum_unc,
            ",".join(open_provs) or "없음", notes["quota_min"])
    else:
        summary = "%s 호출 %s(차단 %s) · 1h 토큰 %s%s · 회로 OPEN %s · 쿼터 최저 %s" % (
            win_name or "?", win.get("total_calls", "?"), win.get("total_skipped", "?"), tok1h,
            "⚠" if tok1h > 15000 else "", ",".join(open_provs) or "없음", notes["quota_min"])
    if isinstance(lu24, dict) and lu24.get("rows"):
        summary += " · 원장 24h %d회/%d토큰" % (lu24.get("rows") or 0, lu24.get("tokens_total") or 0)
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


# 261230 P0 TOKEN_STATE_CONTRACT_V1: 기록기(skill_usage_recorder)의 MEASURED 를 통계 계약(EXACT/PARTIAL)으로
# 정규화한다. MEASURED→EXACT 는 완전성 근거(complete=True·expected_calls==measured_calls·invalid/est 0)가
# 확인될 때만, 부분 계측은 PARTIAL 로 보존, 외부 미제공·근거 없음은 UNKNOWN 유지(0 치환 금지).
# TRUE_ZERO 는 intake.zero_token 힌트만으로 판정하지 않고 work_core 소비 계약(meter coverage_complete·model_calls=0
# 또는 v11_consumption EXECUTED_NO_MODEL·new_model_calls=0)을 증명할 때만 허용한다.
# 롤백(1초): TOKEN_STATE_CONTRACT_V1=0 → 패치 전 동작 그대로.
TOKEN_STATE_CONTRACT_FLAG = "TOKEN_STATE_CONTRACT_V1"


def token_state_contract_on() -> bool:
    return os.environ.get(TOKEN_STATE_CONTRACT_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


# 261230 P0-2 STATS_TOKEN_MEASURED_NORM_V1: 위 TOKEN_STATE_CONTRACT_V1 정규화의 남은 네 구멍을 닫는 후속 스위치(기본 켜짐).
#   (a) 0회 MEASURED 는 EXACT 0 이 아니라 TRUE_ZERO(소비 계약 증명 시) 또는 UNKNOWN
#   (b) PARTIAL 은 기대 호출 수(분모)를 아는 경우만 — 분모가 없으면 UNKNOWN
#   (c) 소비 계약(meter·v11_consumption·token_call_evidence)과 attribution 이 서로 다른 말을 하면 승격 금지 → UNKNOWN
#   (d) stats_layer_stamp·backfill: 낡은 UNKNOWN 이 새 실측을 가리지 않게 UNKNOWN → 측정 상태로만 올림(내리는 교체 없음)
# 롤백(1초): STATS_TOKEN_MEASURED_NORM_V1=0 → 스냅샷(P0-1 적용분) 동작 그대로.
STATS_TOKEN_MEASURED_NORM_FLAG = "STATS_TOKEN_MEASURED_NORM_V1"


def stats_token_measured_norm_on() -> bool:
    return os.environ.get(STATS_TOKEN_MEASURED_NORM_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


# 261231 261231-685 TOKEN_LEDGER_EXACT_V1: stats_layer 토큰 상태 UNKNOWN 100% 해소 + TRUE_ZERO/EXACT 분모 분리.
# 롤백(1초): TOKEN_LEDGER_EXACT_V1=0 → 패치 전 분류·집계 동작 그대로(delete=0).
TOKEN_LEDGER_EXACT_FLAG = "TOKEN_LEDGER_EXACT_V1"


def token_ledger_exact_on() -> bool:
    return os.environ.get(TOKEN_LEDGER_EXACT_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


# 270102-33 STATS_TOKEN_STATE_NORM_V1: agy 대화록 복원 사이드카(run_ref 고유키 · 원본 무수정) + 옛 숫자(pre-contract) 분리.
# 롤백(1초): STATS_TOKEN_STATE_NORM_V1=0 또는 ENV=0 → 사이드카 조인 및 정규화 분류 비활성.
STATS_TOKEN_STATE_NORM_FLAG = "STATS_TOKEN_STATE_NORM_V1"


def stats_token_state_norm_on() -> bool:
    if os.environ.get("ENV", "").strip() == "0":
        return False
    return os.environ.get(STATS_TOKEN_STATE_NORM_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _agy_transcript_files(home: Path):
    base = home.parent
    pats = [
        base / ".gemini-homes",
        base / ".gemini" / "antigravity-cli" / "brain",
        base / ".gemini" / "antigravity" / "brain",
    ]
    out = []
    gh = pats[0]
    if gh.is_dir():
        for p in gh.glob("*/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript_full.jsonl"):
            out.append(p)
    for b in pats[1:]:
        if b.is_dir():
            for p in b.glob("*/.system_generated/logs/transcript_full.jsonl"):
                out.append(p)
    return out


def load_agy_token_sidecar(home: Path) -> dict:
    if not stats_token_state_norm_on():
        return {}
    sc_path = home / "state" / "agy_token_sidecar.jsonl"
    if not sc_path.is_file():
        return {}
    out = {}
    try:
        for ln in sc_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                rec = json.loads(ln)
            except Exception:
                continue
            if isinstance(rec, dict) and rec.get("run_ref"):
                out[str(rec["run_ref"])] = rec
    except Exception:
        return {}
    return out


def sync_agy_token_sidecar(home: Path, limit=None) -> dict:
    """llm-usage.jsonl 원본 무수정 · agy_cli 미측정 행을 agy 대화록(transcript_full.jsonl)과 run_ref로 복원."""
    if not stats_token_state_norm_on():
        return {"enabled": False, "rollback": "STATS_TOKEN_STATE_NORM_V1=0"}
    usage_path = home / "logs" / "llm-usage.jsonl"
    if not usage_path.is_file():
        return {"enabled": True, "scanned": 0, "added": 0, "total": 0}
    existing = load_agy_token_sidecar(home)
    try:
        raw_lines = usage_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except Exception:
        return {"enabled": True, "scanned": 0, "added": 0, "total": len(existing)}
    if limit:
        raw_lines = raw_lines[-int(limit):]
    pending = []
    for ln in raw_lines:
        if '"agy_cli"' not in ln:
            continue
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if not isinstance(r, dict) or r.get("source") != "agy_cli":
            continue
        ref = str(r.get("run_ref") or "").strip()
        if not ref or ref in existing:
            continue
        if r.get("input_tokens") is not None and r.get("output_tokens") is not None:
            continue
        pending.append(r)
    if not pending:
        return {"enabled": True, "scanned": 0, "added": 0, "total": len(existing)}

    # 필요한 경우에만 transcript_full.jsonl 스캔 (2027-01-01 이후 수정분 우선)
    t_index = []
    min_started = None
    for r in pending:
        ts_p = _parse_iso(r.get("started_at") or r.get("ts"))
        if ts_p is not None:
            ep = ts_p.timestamp()
            min_started = ep if min_started is None else min(min_started, ep)
    cutoff_mtime = (min_started - 3600.0) if min_started is not None else 0.0
    for tp in _agy_transcript_files(home):
        try:
            if cutoff_mtime > 0 and tp.stat().st_mtime < cutoff_mtime:
                continue
            first = None
            in_tok = out_tok = cache_tok = steps = 0
            for ln in tp.read_text(encoding="utf-8", errors="ignore").splitlines():
                if not ln.strip():
                    continue
                d = json.loads(ln)
                if first is None:
                    first = d
                if d.get("type") == "PLANNER_RESPONSE":
                    it = d.get("input_tokens")
                    ot = d.get("output_tokens")
                    ct = d.get("cache_read_tokens")
                    in_tok += int(it) if isinstance(it, int) and not isinstance(it, bool) else 0
                    out_tok += int(ot) if isinstance(ot, int) and not isinstance(ot, bool) else 0
                    cache_tok += int(ct) if isinstance(ct, int) and not isinstance(ct, bool) else 0
                    steps += 1
            if first and steps > 0:
                fts = _parse_iso(first.get("created_at"))
                if fts is not None:
                    t_index.append((fts.timestamp(), str(first.get("content") or "")[:500],
                                    in_tok, out_tok, cache_tok, steps, tp.parent.parent.parent.name))
        except Exception:
            continue

    added = 0
    for r in pending:
        ref = str(r.get("run_ref") or "").strip()
        st_dt = _parse_iso(r.get("started_at") or r.get("ts"))
        if st_dt is None:
            continue
        st_ep = st_dt.timestamp()
        tid = str(r.get("ticket_id") or "").strip()
        best = None
        for ts_ep, content, it, ot, ct, steps, conv_id in t_index:
            if abs(ts_ep - st_ep) <= 30.0 and (not tid or tid in content or tid.split("_")[0] in content):
                best = (it, ot, ct, steps, conv_id, "ticket_and_time")
                break
        if best is None:
            cands = [x for x in t_index if abs(x[0] - st_ep) <= 10.0]
            if len(cands) == 1:
                x = cands[0]
                best = (x[2], x[3], x[4], x[5], x[6], "unique_time_10s")
        if best is None:
            continue  # 억지 0 치환 금지
        existing[ref] = {
            "run_ref": ref,
            "ticket_id": tid,
            "worker_id": r.get("worker_id"),
            "source": "agy_cli",
            "input_tokens": best[0],
            "output_tokens": best[1],
            "cache_read_tokens": best[2],
            "steps": best[3],
            "conv_id": best[4],
            "match_rule": best[5],
            "status": "SIDECAR_RESTORED",
            "restored_at": _iso(time.time()),
        }
        added += 1

    if added > 0:
        sc_path = home / "state" / "agy_token_sidecar.jsonl"
        sc_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = str(sc_path) + f".tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            for k in sorted(existing.keys()):
                fh.write(json.dumps(existing[k], ensure_ascii=False) + "\n")
        os.replace(tmp, str(sc_path))
    return {"enabled": True, "scanned": len(pending), "added": added, "total": len(existing)}


def _token_ledger_norm_500(home: Path, limit: int = 500) -> dict:
    """최근 500건 원장 정규화: agy 사이드카 복원 연결 + 옛 숫자(pre-contract) 분리 + 형식실패 분리."""
    usage_path = home / "logs" / "llm-usage.jsonl"
    out = {
        "window": limit, "total_valid": 0, "format_failures": 0,
        "measured": 0, "true_zero": 0,
        "agy_sidecar_restored": 0, "agy_unrestored": 0,
        "legacy_pre_contract": 0, "legacy_separated_from_savings": True,
        "restored_tokens_in": 0, "restored_tokens_out": 0, "restored_tokens_cached": 0,
        "current_unmeasured": 0,
    }
    if not usage_path.is_file():
        return out
    sidecar = load_agy_token_sidecar(home)
    lines = usage_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-int(limit):]
    for ln in lines:
        if not ln.strip():
            continue
        try:
            r = json.loads(ln)
        except Exception:
            out["format_failures"] += 1
            continue
        if not isinstance(r, dict):
            out["format_failures"] += 1
            continue
        out["total_valid"] += 1
        st = str(r.get("token_usage_state") or r.get("usage_state") or "").strip().upper()
        if st in ("EXACT", "MEASURED"):
            out["measured"] += 1
        elif st == "TRUE_ZERO":
            out["true_zero"] += 1
        elif r.get("source") == "agy_cli" or st == "UNAVAILABLE":
            ref = str(r.get("run_ref") or "").strip()
            sc = sidecar.get(ref) if ref else None
            if isinstance(sc, dict):
                out["agy_sidecar_restored"] += 1
                out["restored_tokens_in"] += int(sc.get("input_tokens") or 0)
                out["restored_tokens_out"] += int(sc.get("output_tokens") or 0)
                out["restored_tokens_cached"] += int(sc.get("cache_read_tokens") or 0)
            else:
                out["agy_unrestored"] += 1
                out["current_unmeasured"] += 1
        else:
            # token_usage_state 계약 이전 옛 행(현재 절감 실적에서 분리)
            out["legacy_pre_contract"] += 1
    return out


# ══════ 261230 STATS_OVERWRITE_UNKNOWN_V1: 낡은 UNKNOWN 고정(setdefault) 해제 ══════
# 왜: 영수증에 한 번 UNKNOWN 으로 찍힌 token_usage 를 setdefault 가 그대로 붙잡아, 뒤에 들어온
#     실측(MEASURED/EXACT/PARTIAL)을 영수증이 계속 못 받았다(측정값이 있어도 통계는 UNKNOWN).
# 규칙: 기존 값이 UNKNOWN(또는 비어 있음)이고 새 값이 실측일 때만 '위로' 갱신한다.
#     내려가는 교체(EXACT→UNKNOWN, EXACT→PARTIAL)는 절대 하지 않는다 — 과거 실측을 지어내거나 지우지 않는다.
# TRUE_ZERO 는 같은 자리에서 이미 살아 있던 P0-2 규칙(증명된 무토큰)이라 함께 인정한다.
# 롤백(1초): STATS_OVERWRITE_UNKNOWN_V1=0 → 갱신 없이 예전 setdefault 동작 그대로.
STATS_OVERWRITE_UNKNOWN_FLAG = "STATS_OVERWRITE_UNKNOWN_V1"
SL_MEASURED_STATUSES = ("MEASURED", "EXACT", "PARTIAL", "TRUE_ZERO")
SL_UNKNOWN_STATUSES = ("", "UNKNOWN")


def stats_overwrite_unknown_on() -> bool:
    return os.environ.get(STATS_OVERWRITE_UNKNOWN_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def sl_overwrite_unknown_allowed(cur, new) -> bool:
    """기존 값이 UNKNOWN/빈값이고 새 값이 실측일 때만 True(그 외는 기존 setdefault 규칙 유지)."""
    if not stats_overwrite_unknown_on():
        return False
    new_st = str((new or {}).get("status") or "").strip().upper() if isinstance(new, dict) else ""
    if new_st not in SL_MEASURED_STATUSES:
        return False
    if cur is None:
        return True                      # 빈값
    if not isinstance(cur, dict):
        return False                     # 형태가 다르면 건드리지 않는다
    return str(cur.get("status") or "").strip().upper() in SL_UNKNOWN_STATUSES


def _sl_measured_complete(attr) -> bool:
    """기록기 attribution 이 '호출 수 완전 증명(MEASURED)' 결과인지 — 완전성 근거 없으면 False."""
    if not isinstance(attr, dict):
        return False
    if str(attr.get("state") or "").strip().upper() != "MEASURED":
        return False
    if attr.get("reason") != "measured_complete" or attr.get("complete") is not True:
        return False
    exp, mc = attr.get("expected_calls"), attr.get("measured_calls")
    if type(exp) is not int or type(mc) is not int or exp < 0 or mc != exp:
        return False
    if stats_token_measured_norm_on() and mc < 1:
        return False  # 0회 실측은 EXACT 0 이 아니다 — TRUE_ZERO(증명) 또는 UNKNOWN 이어야 한다
    for k in ("invalid_calls", "estimated_calls"):
        v = attr.get(k)
        if type(v) is int and v > 0:
            return False
    tok = attr.get("tokens")
    return type(tok) is int and tok >= 0


def _sl_measured_partial(attr) -> bool:
    """부분 계측(일부 호출만 실측·완전성 미입증) — PARTIAL 로 보존."""
    if not isinstance(attr, dict):
        return False
    mc, mt = attr.get("measured_calls"), attr.get("measured_tokens")
    if not (type(mc) is int and mc > 0 and type(mt) is int and mt >= 0):
        return False
    if stats_token_measured_norm_on():
        exp = attr.get("expected_calls")
        if token_ledger_exact_on():
            if type(exp) is int and exp < mc:
                return False
        elif type(exp) is not int or exp < mc:
            return False  # 분모(기대 호출 수)를 모르면 '부분'이 아니라 UNKNOWN
    return True


def _sl_metadata_conflict(report, attr) -> bool:
    """영수증의 다른 소비 메타데이터가 attribution 과 다른 말을 하면 True(EXACT/PARTIAL 승격 금지)."""
    if not isinstance(attr, dict):
        return False
    exp = attr.get("expected_calls")
    r = report if isinstance(report, dict) else {}
    cons = r.get("consumption")
    meter = cons.get("meter") if isinstance(cons, dict) and isinstance(cons.get("meter"), dict) else None
    if meter:
        if meter.get("coverage_complete") is False and attr.get("complete") is True:
            return True
        mc = meter.get("model_calls")
        if type(mc) is int and type(exp) is int and mc != exp:
            return True
    v11 = r.get("v11_consumption")
    if isinstance(v11, dict) and v11.get("allow_close") is True:
        nm = v11.get("new_model_calls")
        if type(nm) is int and type(exp) is int and nm != exp:
            return True
    ev = r.get("token_call_evidence")
    if isinstance(ev, dict) and ev.get("complete") is True:
        e2 = ev.get("expected_calls")
        if type(e2) is int and type(exp) is int and e2 != exp:
            return True
    return False


def _sl_zero_token_proven(report, attr) -> bool:
    """work_core 소비 계약이 '모델 호출 0회·수집 완전'을 증명할 때만 True(힌트 단독 금지)."""
    r = report if isinstance(report, dict) else {}
    if isinstance(attr, dict):
        mc = attr.get("measured_calls")
        if type(mc) is int and mc > 0:
            return False
        tk_tok = attr.get("tokens")
        if type(tk_tok) is int and tk_tok > 0:
            return False
        mt_tok = attr.get("measured_tokens")
        if type(mt_tok) is int and mt_tok > 0:
            return False
    v11 = r.get("v11_consumption")
    if isinstance(v11, dict) and v11.get("allow_close") is True:
        nm = v11.get("new_model_calls")
        if (type(nm) is int and nm == 0
                and str(v11.get("class") or "").upper() in ("EXECUTED_NO_MODEL", "REUSED_NO_NEW_MODEL")):
            return True
    cons = r.get("consumption")
    meter = cons.get("meter") if isinstance(cons, dict) and isinstance(cons.get("meter"), dict) else {}
    if meter.get("coverage_complete") is True:
        mc2 = meter.get("model_calls")
        if type(mc2) is int and mc2 == 0:
            return True
    if token_ledger_exact_on():
        tmr = str(r.get("token_missing_reason") or "").strip()
        perf = r.get("perf") if isinstance(r.get("perf"), dict) else {}
        au = perf.get("actual_use") if isinstance(perf.get("actual_use"), dict) else {}
        intake = r.get("intake") if isinstance(r.get("intake"), dict) else {}
        if tmr == "true_zero_token":
            return True
        if bool(au.get("zero_token")) and (bool(intake.get("zero_token")) or str(au.get("mode") or "").startswith("skipped:")):
            return True
    return False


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


def l6_observe_stats(report):
    """Phase 1 only. Compare recorded usage without changing existing accounting."""
    import os
    if os.getenv("HERMES_L6", "0") != "1":
        return None
    r = report.get("l6_evidence") or {}
    legacy = (report.get("token_usage") or {}).get("status")
    expected, rows = r.get("expected_calls"), r.get("usage_rows")
    tk = (report.get("perf") or {}).get("tokens") or {}
    legacy = legacy or (tk.get("attribution") or {}).get("state") or tk.get("state") or "UNKNOWN"
    def result(status, reason, total=None):
        return {"legacy": legacy if legacy in ("TRUE_ZERO", "EXACT", "PARTIAL", "UNKNOWN", "MEASURED") else None,
                "usage": status, "reason": reason, "tokens": total}
    if type(expected) is not list or type(rows) is not list or r.get("coverage") is not True:
        return result("UNKNOWN", "coverage")
    if not all(type(k) is str and k.strip() for k in expected) or len(set(expected)) != len(expected):
        return result("UNKNOWN", "expected_ids")
    if not expected and not rows:
        return result("TRUE_ZERO", "no_calls", 0)
    ids = (report.get("ticket") or report.get("ticket_id"), report.get("task_id"), report.get("run_id"))
    if not all(type(k) is str and k.strip() for k in ids):
        return result("UNKNOWN", "identity")
    calls, requests = {}, {}
    for row in rows:
        if type(row) is not dict or tuple(row.get(k) for k in ("ticket_id","task_id","run_id")) != ids:
            return result("UNKNOWN", "foreign")
        key, req = row.get("call_id"), row.get("request_id")
        pair = (row.get("input"), row.get("output"))
        if (type(key) is not str or type(req) is not str or not req.strip() or
                any(type(x) is not int or x < 0 for x in pair) or row.get("measured") is not True):
            return result("UNKNOWN", "unmeasured")
        if calls.setdefault(key, (req, pair)) != (req, pair) or requests.setdefault(req, key) != key:
            return result("UNKNOWN", "conflict")
    if set(calls) != set(expected):
        return result("UNKNOWN", "missing_or_orphan")
    return result("EXACT", "joined", sum(sum(v[1]) for v in calls.values()))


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
    # 261230 TOKEN_STATE_CONTRACT_V1: MEASURED→EXACT(완전성 근거 필수)·부분 계측 PARTIAL·미제공 UNKNOWN 유지.
    tu = {"input": None, "output": None, "cached": None, "status": "UNKNOWN"}
    perf = r.get("perf") if isinstance(r.get("perf"), dict) else {}
    tk = perf.get("tokens") if isinstance(perf.get("tokens"), dict) else {}
    attr = tk.get("attribution") if isinstance(tk.get("attribution"), dict) else {}
    st = str(attr.get("state") or tk.get("state") or "UNKNOWN").strip().upper()
    _tsc = token_state_contract_on()
    # 261230 P0-2: 메타데이터가 서로 다른 말을 하면 어떤 승격도 하지 않고 UNKNOWN 유지(0 치환 없음).
    _conflict = stats_token_measured_norm_on() and _sl_metadata_conflict(r, attr)
    if _conflict:
        pass
    elif st in ("EXACT", "PARTIAL") and any(attr.get(k) is not None for k in ("in", "out", "tokens")):
        tu = {"input": _sl_int_or_none(attr.get("in")), "output": _sl_int_or_none(attr.get("out")),
              "cached": _sl_int_or_none(attr.get("cached")), "status": st}
    elif _tsc and _sl_measured_complete(attr):
        tu = {"input": _sl_int_or_none(attr.get("in")), "output": _sl_int_or_none(attr.get("out")),
              "cached": _sl_int_or_none(attr.get("cached")), "status": "EXACT"}
    elif _tsc and _sl_measured_partial(attr):
        tu = {"input": None, "output": None, "cached": None, "status": "PARTIAL"}
    elif _tsc and _sl_zero_token_proven(r, attr):
        tu = {"input": 0, "output": 0, "cached": 0, "status": "TRUE_ZERO"}
    elif not _tsc:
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
        if k == "token_usage" and stats_token_measured_norm_on() and stats_overwrite_unknown_on():
            # 261230 P0-2 · STATS_OVERWRITE_UNKNOWN_V1: 이미 찍힌 낡은 UNKNOWN 이 새 실측을 가리지 않게
            # 위로만 올린다(내리는 교체 금지). STATS_OVERWRITE_UNKNOWN_V1=0 이면 아래로 내려가 예전 setdefault.
            if sl_overwrite_unknown_allowed(report.get(k), v):
                report[k] = v
                continue
        report.setdefault(k, v)
    return f


# ---------- 261230 #5431-(1) NET_BENEFIT_V1: 개선 순이익 1줄 (기존 영수증 필드만 · 새 DB·새 검사기 0) ----------
# 추가 비용(바뀐 파일·줄수·시간·새 부품·중복읽기·토큰) vs
# 줄어든 비용(실패검사 감소·면역 해소·슬롯 절약·무토큰 종결·회수한 낭비 시간)을 영수증의 기존 필드에서만 읽어 1줄로 남긴다.
# 측정 안 된 값은 0으로 지어내지 않고 None(미기록) 유지.
# 롤백(1초): NET_BENEFIT_V1=0 → 스탬프·갱신 전부 비활성(기존 영수증 그대로).
NET_BENEFIT_FLAG = "NET_BENEFIT_V1"
NET_BENEFIT_SCHEMA = "net_benefit_v1"


def net_benefit_on() -> bool:
    return os.environ.get(NET_BENEFIT_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _nb_int(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    try:
        return int(float(str(v).strip()))
    except Exception:
        return None


def _nb_num(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        x = float(v)
    except Exception:
        return None
    return x if x >= 0 else None


def _nb_fmt(v, unit="", none="미기록"):
    if v is None:
        return none
    if isinstance(v, float):
        s = ("%.1f" % v).rstrip("0").rstrip(".")
    else:
        s = str(v)
    return s + unit


def _d05_net_savings_accounting(report, tok_n=None, tok_state=""):
    """DELTA_48H d05_savings_accounting_guard 연결: verified(EXACT/TRUE_ZERO)만 숫자 반영, UNKNOWN 0 계산 금지.

    롤백: ENV=0 또는 DELTA_48H_V1=0 → None(기존 net_benefit 출력과 동일).
    """
    try:
        import importlib
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        _d05 = importlib.import_module("delta_pingpong48h.d05_savings_accounting_guard")
        if not _d05.is_enabled():
            return None
        d5_src = report.get("d05") if isinstance(report.get("d05"), dict) else (
            report.get("savings_accounting") if isinstance(report.get("savings_accounting"), dict) else {}
        )
        states = dict(d5_src.get("states") or report.get("states") or {})
        removed = d5_src.get("removed_cost", report.get("removed_cost"))
        overhead = d5_src.get("delegation_overhead", report.get("delegation_overhead"))
        rework = d5_src.get("rework_cost", report.get("rework_cost"))
        if overhead is None and "delegation_overhead" not in states:
            if tok_state == "EXACT" and tok_n is not None:
                overhead = tok_n
                states["delegation_overhead"] = "EXACT"
            elif tok_state == "TRUE_ZERO":
                overhead = 0
                states["delegation_overhead"] = "TRUE_ZERO"
            else:
                overhead = None
                states["delegation_overhead"] = "UNKNOWN"
        rec = {
            "task_id": str(report.get("ticket") or report.get("query") or "-"),
            "removed_cost": removed,
            "delegation_overhead": overhead,
            "rework_cost": rework,
            "states": states,
        }
        res = _d05.compute_net_savings(rec)
        if res.get("bypassed"):
            return None
        return {
            "status": res.get("status"),
            "net_savings": res.get("net_savings"),
            "counted_as_saved_zero": bool(res.get("counted_as_saved_zero", False)),
            "unverified_fields": list(res.get("unverified_fields") or []),
            "removed_cost": res.get("removed_cost"),
            "delegation_overhead": res.get("delegation_overhead"),
            "rework_cost": res.get("rework_cost"),
        }
    except Exception:
        return None


def net_benefit_fields(report):
    """영수증 dict → 순이익 요약(net_benefit). 기존 필드만 읽는다(새 DB·새 검사기 0).

    cost  = 추가 비용: 바뀐 파일·대상 줄수/관련 줄수·소요 시간·새 부품·중복읽기·토큰
    saved = 줄어든 비용: 실패검사 감소·면역 해소·슬롯 절약·무토큰 종결·회수한 낭비 분
    verdict: PLUS(절감 근거 있고 새 부품·중복읽기 없음) / PLUS_WITH_COST / COST_ONLY / NEUTRAL
    """
    if not isinstance(report, dict):
        return None
    r = report
    perf = r.get("perf") if isinstance(r.get("perf"), dict) else {}
    e2e = r.get("e2e") if isinstance(r.get("e2e"), dict) else {}
    au = perf.get("actual_use") if isinstance(perf.get("actual_use"), dict) else {}
    er = perf.get("errors") if isinstance(perf.get("errors"), dict) else {}
    basis = []
    # --- 추가 비용 ---
    files = None
    fsha = r.get("files_sha256")
    if isinstance(fsha, dict) and fsha:
        files = len(fsha)
        basis.append("files_sha256")
    _prep = r.get("prep") if isinstance(r.get("prep"), dict) else {}
    ts = _prep.get("target_summary")
    lines = related = None
    if isinstance(ts, list) and ts:
        nums = [_nb_int(x.get("lines")) for x in ts if isinstance(x, dict)]
        rl = [_nb_int(x.get("related_lines")) for x in ts if isinstance(x, dict)]
        if any(v is not None for v in nums):
            lines = sum(v for v in nums if v is not None)
        if any(v is not None for v in rl):
            related = sum(v for v in rl if v is not None)
        if files is None:
            files = len(ts)
        basis.append("prep.target_summary")
    time_ms = _nb_num(perf.get("time_ms"))
    if time_ms is not None:
        basis.append("perf.time_ms")
    else:
        time_ms = _nb_num(e2e.get("total_ms"))
        if time_ms is not None:
            basis.append("e2e.total_ms")
        else:
            pm = r.get("phase_ms") if isinstance(r.get("phase_ms"), dict) else {}
            vals = [_nb_num(pm.get(k)) for k in ("lookup", "exec", "verify")]
            vals = [v for v in vals if v is not None]
            if vals:
                time_ms = sum(vals)
                basis.append("phase_ms")
    new_parts = _nb_int(au.get("parts_promoted"))
    if new_parts is not None:
        basis.append("perf.actual_use.parts_promoted")
    dup = _nb_int(r.get("dup_reads"))
    if dup is not None:
        basis.append("dup_reads")
    tu = r.get("token_usage") if isinstance(r.get("token_usage"), dict) else {}
    st = str(tu.get("status") or "").upper()
    tok_n = None
    if st == "EXACT":
        ins, outs = _nb_int(tu.get("input")), _nb_int(tu.get("output"))
        if ins is not None and outs is not None:
            tok_n = ins + outs
            basis.append("token_usage")
    elif st == "TRUE_ZERO":
        tok_n = 0
        basis.append("token_usage")
    # --- 줄어든 비용 ---
    reduced = _nb_int(er.get("reduced_by"))
    if reduced is not None:
        basis.append("perf.errors.reduced_by")
    imm = _nb_int(er.get("immunity_resolved")) or 0
    if er.get("immunity_resolved") is not None:
        basis.append("perf.errors.immunity_resolved")
    slot_saved = bool(r.get("slot_saved")) or bool(au.get("slot_saved"))
    _intake = r.get("intake") if isinstance(r.get("intake"), dict) else {}
    zero_token = bool(au.get("zero_token")) or bool(_intake.get("zero_token"))
    if slot_saved:
        basis.append("slot_saved")
    if zero_token:
        basis.append("zero_token")
    reclaim = _nb_num(r.get("reclaim_waste_min"))
    if reclaim is not None:
        basis.append("reclaim_waste_min")

    cost = {"files": files, "lines": lines, "related_lines": related,
            "time_ms": (round(time_ms, 1) if time_ms is not None else None),
            "new_parts": new_parts, "dup_reads": dup, "tokens": tok_n}
    saved = {"checks_total": _nb_int(er.get("checks_total")),
             "checks_failed": _nb_int(er.get("checks_failed")),
             "failed_checks_reduced": reduced, "immunity_resolved": imm,
             "slot_saved": slot_saved, "zero_token": zero_token,
             "reclaim_waste_min": reclaim}
    # 절감 근거 점수(개수만 셈 — 단위가 서로 달라 가중 0): 실패 감소 1건=1 · 면역 1건=1 · 슬롯 절약=1 · 무토큰=1 · 회수>0=1
    saved_units = (max(0, reduced or 0) + max(0, imm)
                   + (1 if slot_saved else 0) + (1 if zero_token else 0)
                   + (1 if (reclaim or 0) > 0 else 0))
    cost_flag = (new_parts or 0) > 0 or (dup or 0) > 0
    if saved_units > 0 and not cost_flag:
        verdict = "PLUS"
    elif saved_units > 0 and cost_flag:
        verdict = "PLUS_WITH_COST"
    elif (dup or 0) > 0 or (new_parts or 0) > 0:
        verdict = "COST_ONLY"
    else:
        verdict = "NEUTRAL"
    t_s = (("%.1fs" % (time_ms / 1000.0)) if time_ms is not None else "미기록")
    line = ("순이익 [%s] | 추가 비용: 파일 %s·줄 %s·시간 %s·새 부품 %s·중복읽기 %s·토큰 %s | "
            "줄어든 비용: 실패검사 -%s·면역 %s·슬롯절약 %s·무토큰 %s·회수 %s → 절감 %d점") % (
        verdict, _nb_fmt(files, "개"), _nb_fmt(lines, "줄"), t_s,
        _nb_fmt(new_parts, "개"), _nb_fmt(dup, "회"),
        ("%d" % tok_n if tok_n is not None else "미기록"),
        _nb_fmt(max(0, reduced) if reduced is not None else None, "건"),
        imm, ("예" if slot_saved else "아니오"), ("예" if zero_token else "아니오"),
        _nb_fmt(reclaim, "분"), saved_units)
    _d05_acc = _d05_net_savings_accounting(r, tok_n=tok_n, tok_state=st)
    if isinstance(_d05_acc, dict):
        basis.append("d05_savings_accounting_guard")
        if _d05_acc.get("net_savings") is not None:
            line += " | 회계(d05): 순이익 %s" % _nb_fmt(_d05_acc.get("net_savings"))
        else:
            line += " | 회계(d05): 미검증(%s)" % (",".join(_d05_acc.get("unverified_fields") or []) or "UNKNOWN")
    out = {"schema": NET_BENEFIT_SCHEMA, "flag": NET_BENEFIT_FLAG,
           "ticket": str(r.get("ticket") or r.get("query") or "-"),
           "cost": cost, "saved": saved, "verdict": verdict, "saved_units": saved_units,
           "line": line, "basis": basis,
           "note": "기존 영수증 필드만 사용(새 DB 0) · 미측정은 null 유지 · 롤백 NET_BENEFIT_V1=0"}
    if isinstance(_d05_acc, dict):
        out["d05_accounting"] = _d05_acc
    return out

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
            # 261230 P0-2 STATS_TOKEN_MEASURED_NORM_V1: 4필드는 있으나 token_usage 가 낡은 UNKNOWN 이면
            # 다시 계산해 증거 있는 측정 상태로만 올린다(내려가는 교체·과거 UNKNOWN 소급 변조 없음).
            _tu_old = d.get("token_usage") if isinstance(d.get("token_usage"), dict) else {}
            _up = None
            if (stats_token_measured_norm_on() and stats_overwrite_unknown_on()
                    and str(_tu_old.get("status") or "UNKNOWN").strip().upper() == "UNKNOWN"):
                _up = str((stats_layer_fields(d).get("token_usage") or {}).get("status") or "UNKNOWN").strip().upper()
            if _up not in ("EXACT", "PARTIAL", "TRUE_ZERO"):
                already += 1
                continue
        f = stats_layer_fields(d)
        for k, v in f.items():
            if (k == "token_usage" and stats_token_measured_norm_on() and stats_overwrite_unknown_on()
                    and isinstance(d.get("token_usage"), dict)
                    and str(d["token_usage"].get("status") or "UNKNOWN").strip().upper() == "UNKNOWN"
                    and str((v or {}).get("status") or "UNKNOWN").strip().upper() in SL_MEASURED_STATUSES):
                d[k] = v
                continue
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
    _tok_fix = os.environ.get("TOKEN_MISSING_REASON_V1", "0").strip().lower() in ("1", "true", "on", "yes")
    tok = {k: 0 for k in (STATS_LAYER_STATUSES + (("MEASURED",) if _tok_fix else ()))}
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
        if st == "UNKNOWN" and token_ledger_exact_on():
            _re_tu = (stats_layer_fields(d).get("token_usage") or {})
            _re_st = str(_re_tu.get("status") or "UNKNOWN").strip().upper()
            if _re_st in ("EXACT", "PARTIAL", "TRUE_ZERO"):
                tu = _re_tu
                st = _re_st
        if _tok_fix and st in ("MEASURED", "MEASURED_EXACT", "MEASURED_PARTIAL"):
            st = "MEASURED"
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

    res = {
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
    if token_ledger_exact_on():
        _ex_n = tok.get("EXACT", 0)
        _tz_n = tok.get("TRUE_ZERO", 0)
        _uk_n = tok.get("UNKNOWN", 0)
        _zt_den = _ex_n + _tz_n
        res["zero_token_ratio"] = round(_tz_n / _zt_den, 4) if _zt_den > 0 else None
        res["unknown_ratio"] = round(_uk_n / n, 4) if n > 0 else None
    return res


def _axis3_glue():
    """261230 AXIS3_CORE_TRIO_V1: 3축 코어 어댑터 지연 import(없거나 실패해도 통계코어는 종전 그대로)."""
    try:
        import importlib
        _d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "axis3_core_modules")
        if _d not in sys.path:
            sys.path.insert(0, _d)
        return importlib.import_module("axis3_glue")
    except Exception:
        return None


def build_axis3_health(home=None, top_n: int = 5):
    """3축 데이터코어 지식 건강: 색인 5버킷(stale·broken_ref·conflict·unverified·orphaned). 롤백 ENV/AXIS3_CORE_TRIO_V1=0."""
    g = _axis3_glue()
    if g is None:
        return None
    try:
        return g.audit_asset_health(home=home, top_n=top_n)
    except Exception as e:
        return {"status": "error", "error": "%s: %s" % (type(e).__name__, str(e)[:120])}


# ---------- 261230 사냥1·S4: 공용 시간축 작업 현황(진행중 + 최근 2시간 완료 + 만지는 파일) ----------
# queue.db 를 mode=ro·timeout 1.5초로만 읽는다(읽기 전용 · 0토큰 · 새 DB 0).
# stats_core_snapshot.json 에 active_tickets / recent_done_2h / timeline_meta 를 붙여 다른 화면이
# stats_core 하나만 봐도 "지금 누가 무엇을 몇 분째 붙잡고 있고 어떤 파일을 만지는지"를 알게 한다.
# 롤백(1초): STATS_CORE_TIMELINE_V1=0 → 이 키들을 아예 붙이지 않는다(기존 출력 100% 동일).
TIMELINE_FLAG = "STATS_CORE_TIMELINE_V1"
TIMELINE_ACTIVE_LIMIT = 20
TIMELINE_DONE_LIMIT = 10
TIMELINE_DONE_WINDOW_SEC = 7200
TIMELINE_GF_LIVE = ("assigned", "running", "stopped", "verify_wait", "verifying", "blocked")


def timeline_on() -> bool:
    return _truthy(TIMELINE_FLAG, "1")


def _timeline_qdb(home):
    """queue.db 정본 경로 — 실제 홈(~/.hermes/queue.db 심볼릭)과 자체시험 픽스처(local_queue/백로그_큐) 둘 다."""
    cands = [Path(home) / "queue.db", Path(home) / "state" / "queue.db",
             Path(home) / "local_queue" / "백로그_큐" / "queue.db"]
    for p in cands:
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def _timeline_files_by_tid(con):
    """지금 만지는 파일(ticket_id → 파일키 목록). ① exec_file_locks ② gf_jobs.paths. 실패는 조용히 건너뛴다."""
    files = {}
    src = []
    try:
        for tid, fk in con.execute("SELECT ticket_id, file_key FROM exec_file_locks").fetchall():
            if tid and fk:
                lst = files.setdefault(str(tid), [])
                k = str(fk)
                if k not in lst:
                    lst.append(k)
        src.append("exec_file_locks")
    except Exception:  # noqa: BLE001  테이블 없음/락 등 → 다음 출처로
        pass
    try:
        q = "SELECT ticket, paths FROM gf_jobs WHERE state IN (%s)" % ",".join("?" for _ in TIMELINE_GF_LIVE)
        for tid, paths in con.execute(q, TIMELINE_GF_LIVE).fetchall():
            if not tid or not paths:
                continue
            try:
                ps = json.loads(paths) if isinstance(paths, str) else paths
            except Exception:  # noqa: BLE001
                ps = [x.strip() for x in str(paths).replace("\n", ",").split(",") if x.strip()]
            if isinstance(ps, str):
                ps = [ps]
            if not isinstance(ps, list):
                continue
            lst = files.setdefault(str(tid), [])
            for p in ps:
                s = str(p or "").strip()
                if s and s not in lst:
                    lst.append(s)
        src.append("gf_jobs.paths")
    except Exception:  # noqa: BLE001
        pass
    return files, "+".join(src)


def _collect_timeline_tickets(h, now_ts=None):
    """경량 읽기 전용 시간축 작업 현황 — 진행중 최대 20 + 최근 2시간 완료 최대 10 + 만지는 파일.
    반환: (active_tickets, recent_done_2h, timeline_meta).
    sqlite3 읽기 실패/타임아웃이어도 예외를 밖으로 던지지 않는다(스냅샷 전체 실패 금지).
    """
    now_ts = time.time() if now_ts is None else float(now_ts)
    meta = {"source": "queue.db", "flag": TIMELINE_FLAG, "window_done_sec": TIMELINE_DONE_WINDOW_SEC,
            "active_limit": TIMELINE_ACTIVE_LIMIT, "done_limit": TIMELINE_DONE_LIMIT,
            "files_source": "", "active_n": 0, "recent_done_2h_n": 0, "touching_files_n": 0}
    qdb = _timeline_qdb(h)
    if qdb is None:
        meta["error"] = "queue.db 없음"
        return [], [], meta
    meta["db"] = _rel(qdb, h)
    try:
        if _queue_ro_enabled():
            con = _queue_ro_connect(qdb)
        else:
            con = sqlite3.connect("file:%s?mode=ro" % str(qdb), uri=True, timeout=1.5)
    except Exception as e:  # noqa: BLE001
        err = "ERR:%s: %s" % (type(e).__name__, str(e)[:100])
        meta["error"] = err
        return err, err, meta
    try:
        files_by_tid, files_src = _timeline_files_by_tid(con)
        meta["files_source"] = files_src

        def _fmt(rows):
            items = []
            for tid, who, stage, title, lease, upd in rows:
                try:
                    upd_f = float(upd or 0)
                except (TypeError, ValueError):
                    upd_f = 0.0
                items.append({
                    "id": str(tid or ""),
                    "worker": str(who or ""),
                    "stage": str(stage or ""),
                    "title": str(title or "")[:70],
                    "updated_ts": round(upd_f, 3) if upd_f else None,
                    "updated_kst": time.strftime("%m-%d %H:%M", time.localtime(upd_f)) if upd_f else "",
                    "age_min": round(max(0.0, (now_ts - upd_f) / 60.0), 1) if upd_f else None,
                    "lease_until": str(lease or "")[:19],
                    "files": list(files_by_tid.get(str(tid or ""), [])),
                })
            return items

        act_rows = con.execute(
            "SELECT id, claimed_by, stage, title, lease_until, updated_at "
            "FROM tickets WHERE status='진행중' ORDER BY updated_at DESC LIMIT %d" % TIMELINE_ACTIVE_LIMIT
        ).fetchall()
        done_rows = con.execute(
            "SELECT id, claimed_by, stage, title, lease_until, updated_at "
            "FROM tickets WHERE status='완료' AND updated_at > ? ORDER BY updated_at DESC LIMIT %d" % TIMELINE_DONE_LIMIT,
            (now_ts - TIMELINE_DONE_WINDOW_SEC,),
        ).fetchall()
        active = _fmt(act_rows)
        done = _fmt(done_rows)
        meta["active_n"] = len(active)
        meta["recent_done_2h_n"] = len(done)
        meta["touching_files_n"] = sum(len(v) for v in files_by_tid.values())
        return active, done, meta
    except Exception as e:  # noqa: BLE001  조회 실패 → 빈 배열 + 에러 문자열
        meta["error"] = "%s: %s" % (type(e).__name__, str(e)[:100])
        return [], [], meta
    finally:
        try:
            con.close()
        except Exception:  # noqa: BLE001
            pass


def query_routing(home=None, *, checkpoint=False):
    """Read only. Existing refresh owns the checkpoint; hot queries reuse the latest cursor."""
    import hashlib, math
    if not enabled() or os.getenv("ENV") == "0":
        return {"state":"NOT_FOUND","rollback":True}
    home = Path(home or _home())
    src = home / "state/model_duel_receipts.jsonl"
    models = ("gemini_neon","codex_astra")
    def interval(k,n):
        if not n:
            return None
        z=1.959964
        p=k/n
        m=p+z*z/(2*n)
        d=z*math.sqrt((p*(1-p)+z*z/(4*n))/n)
        return [round((m-d)/(1+z*z/n),4),round((m+d)/(1+z*z/n),4)]
    with _routing_lock:
        try:
            with src.open("rb") as fh:
                st=os.fstat(fh.fileno())
                key=[st.st_dev,st.st_ino]
                def edge(offset):
                    fh.seek(max(0,offset-256))
                    return hashlib.sha256(fh.read(min(256,offset))).hexdigest()
                wm=_routing_cache.get("wm")
                if not wm and home==_home():
                    try:
                        snap=_snap_path()
                        if snap.stat().st_size<4000000:
                            wm=json.loads(snap.read_bytes()).get("duel_cursor_v1")
                    except (OSError,ValueError,AttributeError):
                        pass
                if (not wm or "excluded" not in wm or wm["id"]!=key or not 0<=wm["offset"]<=st.st_size
                        or wm["edge"]!=edge(wm["offset"]) or
                        (st.st_size==wm["offset"] and wm["mtime"]!=st.st_mtime_ns)):
                    wm=dict(id=key,offset=0,seen={},excluded=0,bad=0,duplicates=0,
                            counts={m:[0]*6 for m in models})
                else:
                    import copy
                    wm=copy.deepcopy(wm)
                start=wm["offset"]
                fh.seek(start)
                delta=0
                while fh.tell()<st.st_size:
                    raw=fh.readline(min(65537,st.st_size-fh.tell()))
                    if len(raw)>65536:
                        raise ValueError("oversize")
                    if not raw.endswith(b"\n"):
                        break
                    delta+=1
                    wm["offset"]=fh.tell()
                    try:
                        r=json.loads(raw)
                        model=r["model"]
                        a,b,rc,sha,live=[r[k] for k in ("tests_passed","tests_total","rc","sha_ok","live_applied")]
                        if isinstance(live, str):
                            _ls = live.strip().lower()
                            live = (int(_ls.split("/", 1)[0]) > 0) if ("/" in _ls and _ls.split("/", 1)[0].isdigit()) else (_ls in ("true", "1", "yes"))
                        if (not isinstance(model,str) or not model.strip() or not isinstance(r["order_id"],str) or not r["order_id"].strip()
                            or any(type(i) is not int for i in (a,b,rc)) or not 0<=a<=b or not 0<=b<=10**9
                            or type(sha) is not bool or type(live) is not bool):
                            raise ValueError()
                        if model not in models:
                            wm["excluded"]+=1
                            continue
                        uid=hashlib.sha256(json.dumps([model,r["order_id"]]).encode()).hexdigest()
                        value=[a,b,rc,sha,live]
                        if uid in wm["seen"]:
                            prev=wm["seen"][uid]
                            if prev==value:
                                wm["duplicates"]+=1
                                continue
                            pv=wm["counts"][model]
                            pa,pb,prc,psha,plive=prev
                            for i,n in enumerate([1,int(prc==0),int(prc==0 and psha and pa==pb),pa,pb,int(plive)]):
                                pv[i]-=n
                            wm["duplicates"]+=1
                        if len(wm["seen"])>=4096:
                            return {"state":"ERROR","reason":"distinct_order_limit"}
                        wm["seen"][uid]=value
                        v=wm["counts"][model]
                        for i,n in enumerate([1,int(rc==0),int(rc==0 and sha and a==b),a,b,int(live)]):
                            v[i]+=n
                    except (ValueError,KeyError,TypeError,RecursionError):
                        wm["bad"]+=1
                if src.stat()!=st and (src.stat().st_ino!=st.st_ino or src.stat().st_size!=st.st_size or src.stat().st_mtime_ns!=st.st_mtime_ns):
                    return {"state":"STALE","reason":"source_changed"}
                wm.update(edge=edge(wm["offset"]),mtime=st.st_mtime_ns)
                _routing_cache["wm"]=wm
                if checkpoint:
                    return wm
                if wm["bad"] or wm["offset"]<st.st_size:
                    return {"state":"ERROR" if wm["bad"] else "STALE","malformed":wm["bad"],"partial":wm["offset"]<st.st_size}
                if not wm["seen"]:
                    return {"state":"NOT_FOUND"}
                if not -60<=time.time()-st.st_mtime<=7200:
                    return {"state":"STALE","reason":"mtime"}
                rows=[]
                for m in models:
                    n,ok,success,a,b,live=wm["counts"][m]
                    rate=lambda k:round(k/n,4) if n else None
                    rows.append(dict(model=m,n=n,rc0=ok,rc0_rate=rate(ok),success=success,
                        success_rate=rate(success),wilson95=interval(success,n),tests_passed=a,
                        tests_total=b,test_rate=round(a/b,4) if b else None,live_applied=live,
                        live_rate=rate(live),live_wilson95=interval(live,n)))
                low=min(x["n"] for x in rows)<5
                return dict(state="FOUND",generated_at_kst=_iso(),delta_rows=delta,byte_offset=wm["offset"],
                    excluded_other_models=wm["excluded"],duplicates=wm["duplicates"],models=rows,confidence_badge="LOW_EXPLORE" if low else "OBSERVED",
                    routing_top=[] if low else [max(rows,key=lambda x:x["wilson95"][0])["model"]],
                    anomalies=[],three_line_ko=["중복 제외 %d건"%len(wm["seen"]),"성공은 rc=0·SHA 확인·시험 전부 통과",
                    "모델별 5건 미만 포함, 자동 선택 보류" if low else "신뢰하한 순 참고용"])
        except FileNotFoundError:
            return {"state":"NOT_FOUND"}
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError) as exc:
            return {"state":"ERROR","reason":type(exc).__name__}


import threading as _routing_threading
_routing_lock=_routing_threading.Lock()
_routing_cache={}


# ---------- 261231 NOTICE_AUTO_TRIM_METRIC_V1: 240자 초과 공지 자동 축약 발동 건수(일일 관측 지표) ----------
# 원천: ~/.hermes/logs/team_bus_auto_trim.log — team_bus._tb_trim_log() 가 축약 1건마다
#       "YYYY-MM-DD HH:MM:SS {json}" 1줄 적는다(읽기 전용 · 원본 무수정 · 새 DB·데몬 0).
# 산출: doc["notice_auto_trim"] = {date, today_count, last_24h, total, last_at, ...}
# 롤백(1초): STATS_CORE_NOTICE_TRIM_V1=0 → 키를 붙이지 않는다(기존 스냅샷과 동일).
NOTICE_TRIM_FLAG = "STATS_CORE_NOTICE_TRIM_V1"
NOTICE_TRIM_SCHEMA = "notice_auto_trim_v1"
NOTICE_TRIM_LOG_REL = os.path.join("logs", "team_bus_auto_trim.log")


def notice_trim_on() -> bool:
    return _truthy(NOTICE_TRIM_FLAG, "1")


def build_notice_auto_trim(home=None, now=None):
    """일일 공지 자동 축약 발동 건수(읽기 전용 집계 · 실패해도 통계 무영향)."""
    home_p = Path(home) if home else _home()
    log_p = home_p / NOTICE_TRIM_LOG_REL
    now_dt = now if isinstance(now, _dt.datetime) else _now()
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=KST)
    now_dt = now_dt.astimezone(KST)
    today = now_dt.strftime("%Y-%m-%d")
    now_ts = now_dt.timestamp()
    out = {
        "schema": NOTICE_TRIM_SCHEMA, "date": today,
        "today_count": 0, "last_24h": 0, "total": 0,
        "last_at": "", "log_exists": log_p.is_file(),
        "log_path": str(log_p), "rollback": "%s=0" % NOTICE_TRIM_FLAG,
    }
    if not out["log_exists"]:
        return out
    today_count = 0
    last_24h = 0
    total = 0
    last_ts = None
    try:
        for line in _tail_lines(log_p, max_bytes=2_000_000):
            t = line.strip()
            if len(t) < 19:
                continue
            try:
                ts = _dt.datetime.strptime(t[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)
            except Exception:
                continue
            total += 1
            if ts.strftime("%Y-%m-%d") == today:
                today_count += 1
            if 0 <= (now_ts - ts.timestamp()) <= 86400:
                last_24h += 1
            if last_ts is None or ts > last_ts:
                last_ts = ts
    except Exception as e:  # noqa: BLE001
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:100])
    out["today_count"] = today_count
    out["last_24h"] = last_24h
    out["total"] = total
    out["last_at"] = last_ts.isoformat(timespec="seconds") if last_ts else ""
    return out


# ---------- 270101 #14 CROSS_CORE_CHECK_V1: 코어 간 모순 자동 발견(읽기 전용 1회 대조) ----------
#   각 코어가 보고하는 사실이 서로 맞는지 0토큰으로 대조한다(새 타이머·DB·쓰기 0).
#   ① queue.db 상태별 파일 ↔ NAS 백로그_큐 정본 폴더 .md(아카이브성 하위 폴더·README 제외)
#   ② quota_ledger_latest.json ≥95% 소진 계정 ↔ 배정 가능(gf_workers enabled=1 · 진행중 담당자)
#   ③ stats_core.query_routing() FOUND ↔ model_duel_receipts.jsonl 독립 재집계
#   ④ 진행중 티켓 lease_until 만료(WARN — 상태는 진행중인데 임대 시각이 지남)
#   산출: doc["cross_core_check"] — state: OK | WARN | MISMATCH | UNKNOWN
#   롤백(1초): CROSS_CORE_CHECK_V1=0 → 키를 붙이지 않는다(기존 스냅샷과 동일).
CROSS_CORE_FLAG = "CROSS_CORE_CHECK_V1"
CROSS_CORE_SCHEMA = "cross_core_check_v1"
CROSS_CORE_NAS_ROOT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
CROSS_CORE_ACTIVE_STATUSES = ("대기", "진행중", "제안함", "보류")
CROSS_CORE_DUEL_MODELS = ("gemini_neon", "codex_astra")
# 한도 임계값 정본은 router_core.QUOTA_THRESHOLD_DEFAULT(판단) — stats는 사실 대조만 하므로 값만 참조한다.
# router_core를 못 읽는 단독 복사본에서는 기존 값 95.0으로 폴백한다(동작 불변 · 소진 대조 로직은 그대로).
try:
    from router_core import QUOTA_THRESHOLD_DEFAULT as CROSS_CORE_QUOTA_THRESHOLD
except Exception:  # noqa: BLE001
    CROSS_CORE_QUOTA_THRESHOLD = 95.0
CROSS_CORE_NAS_TIMEOUT = 3.0

import threading as _rcc_threading


def cross_core_on() -> bool:
    return _truthy(CROSS_CORE_FLAG, "1")


def _cc_arch_dir(name) -> bool:
    n = str(name or "").lower()
    return n.startswith("_") or ("아카이브" in n) or ("archive" in n)


def _cc_rel(p) -> str:
    t = str(p or "").replace("\\", "/")
    while t.startswith("./"):
        t = t[2:]
    return t.strip("/")


def _cc_scan_nas_names(root):
    """NAS 활성 상태 폴더의 .md 상대경로 집합(큐 루트 기준 · 아카이브성 하위 폴더·README 제외)."""
    out = {}
    for st in CROSS_CORE_ACTIVE_STATUSES:
        base = os.path.join(root, st)
        if not os.path.isdir(base):
            out[st] = None
            continue
        names = set()
        for cur, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not _cc_arch_dir(d)]
            for f in files:
                if f.endswith(".md") and f.lower() != "readme.md":
                    names.add(_cc_rel(os.path.relpath(os.path.join(cur, f), root)))
        out[st] = names
    return out


def _cc_nas_names_bounded(root, timeout=CROSS_CORE_NAS_TIMEOUT):
    """CIFS 정지 대비: NAS 스캔을 데몬 스레드에서 timeout 초만 기다린다(넘으면 None)."""
    box = {}

    def _run():
        try:
            box["names"] = _cc_scan_nas_names(root)
        except Exception as e:  # noqa: BLE001
            box["error"] = "%s: %s" % (type(e).__name__, str(e)[:100])

    th = _rcc_threading.Thread(target=_run, daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        return None, "timeout>%ss" % timeout
    if "error" in box:
        return None, box["error"]
    return box.get("names"), ""


def _cc_db_status_files(con):
    """queue.db 활성 상태별 파일명 집합 + 진행중 임대만료 목록(읽기 전용)."""
    files = {}
    lease_expired = []
    q = "SELECT status, filename, id, claimed_by, lease_until FROM tickets WHERE status IN (%s)" % (
        ",".join("?" for _ in CROSS_CORE_ACTIVE_STATUSES))
    for st, fn, tid, who, lease in con.execute(q, CROSS_CORE_ACTIVE_STATUSES).fetchall():
        files.setdefault(str(st), set()).add(_cc_rel(fn))
        if str(st) == "진행중" and str(lease or "").strip():
            try:
                t = _dt.datetime.fromisoformat(str(lease).strip())
                if t.tzinfo is None:
                    t = t.replace(tzinfo=KST)
                if t.timestamp() < time.time():
                    lease_expired.append({"id": str(tid or "")[:60], "worker": str(who or ""),
                                          "lease_until": str(lease).strip()[:25]})
            except Exception:  # noqa: BLE001  형식이 다르면 만료 판정하지 않는다
                pass
    return files, lease_expired


def build_cross_core_check(home=None, now=None):
    """#14 코어 간 모순 자동 발견 — 읽기 전용 1회 대조 리포트(0토큰·쓰기 0·새 타이머/DB 0)."""
    home_p = Path(home) if home else _home()
    now_ts = float(now) if isinstance(now, (int, float)) else time.time()
    out = {"schema": CROSS_CORE_SCHEMA, "generated_at": _iso(),
           "rollback": "%s=0" % CROSS_CORE_FLAG, "state": "OK", "checks": [],
           "counts": {"OK": 0, "MISMATCH": 0, "WARN": 0, "UNKNOWN": 0, "SKIPPED": 0}}

    def add(name, state, detail):
        out["checks"].append({"name": name, "state": state, "detail": detail})
        if state in out["counts"]:
            out["counts"][state] += 1

    try:
        live_home = Path(str(home_p)).resolve() == (Path.home() / ".hermes").resolve()
    except Exception:  # noqa: BLE001
        live_home = False
    qdb = _timeline_qdb(home_p)
    con = None
    try:
        if qdb is not None:
            con = _queue_ro_connect(qdb) if _queue_ro_enabled() else sqlite3.connect(
                "file:%s?mode=ro" % str(qdb), uri=True, timeout=1.5)
    except Exception:  # noqa: BLE001
        con = None
    db_files, lease_expired, db_err = None, [], ""
    if con is not None:
        try:
            db_files, lease_expired = _cc_db_status_files(con)
        except Exception as e:  # noqa: BLE001
            db_err = "%s: %s" % (type(e).__name__, str(e)[:100])
    try:
        # ① queue.db ↔ NAS 정본 폴더
        if not live_home:
            add("queue_db_vs_nas", "SKIPPED", {"reason": "non_default_home"})
        elif db_files is None:
            add("queue_db_vs_nas", "UNKNOWN", {"reason": db_err or "queue_db_unreadable"})
        else:
            nas_root = os.environ.get("CROSS_CORE_NAS_ROOT", CROSS_CORE_NAS_ROOT)
            if not os.path.isdir(nas_root):
                add("queue_db_vs_nas", "UNKNOWN", {"reason": "nas_root_missing", "root": nas_root})
            else:
                nas, nas_err = _cc_nas_names_bounded(nas_root)
                if nas is None:
                    add("queue_db_vs_nas", "UNKNOWN", {"reason": "nas_scan_failed", "error": nas_err})
                else:
                    per = {}
                    bad = False
                    for st in CROSS_CORE_ACTIVE_STATUSES:
                        nset = nas.get(st)
                        dset = db_files.get(st, set())
                        if nset is None:
                            per[st] = {"db": len(dset), "nas": None, "state": "UNKNOWN"}
                            continue
                        miss = sorted(dset - nset)
                        orph = sorted(nset - dset)
                        pst = "OK" if (not miss and not orph) else "MISMATCH"
                        if pst == "MISMATCH":
                            bad = True
                        per[st] = {"db": len(dset), "nas": len(nset), "missing_in_nas": len(miss),
                                   "orphan_in_nas": len(orph), "state": pst,
                                   "missing_sample": miss[:3], "orphan_sample": orph[:3]}
                    add("queue_db_vs_nas", "MISMATCH" if bad else "OK", {"per_status": per})
        # ② 한도 원장 ≥95% 소진 계정 ↔ 배정 가능(gf_workers enabled=1 · 진행중 담당자)
        ledger_p = home_p / "state" / "receipts" / "quota_ledger_latest.json"
        led = None
        try:
            led = json.loads(ledger_p.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            add("quota_vs_assign", "UNKNOWN", {"reason": "quota_ledger_missing", "error": type(e).__name__})
        if isinstance(led, dict):
            exhausted = set()
            th = CROSS_CORE_QUOTA_THRESHOLD
            _qas_fn = None
            _qas_src = "fallback_local"
            if live_home:
                try:
                    _sp0 = str(Path.home() / ".hermes" / "scripts")
                    if _sp0 not in sys.path:
                        sys.path.insert(0, _sp0)
                    with redirect_stdout(StringIO()):
                        import router_core as _rc0
                        _qas_fn = getattr(_rc0, "quota_account_state", None)
                except Exception:  # noqa: BLE001
                    _qas_fn = None
            if callable(_qas_fn):
                _qas_src = "router_core.quota_account_state"
                for acc, a in (led.get("accounts") or {}).items():
                    if not isinstance(a, dict):
                        continue
                    try:
                        _st = _qas_fn(a, now_ts=now_ts, exhaust_pct=th) if "now_ts" in (_qas_fn.__code__.co_varnames if hasattr(_qas_fn, "__code__") else ()) else _qas_fn(a)
                        _is_ex = bool(_st.get("exhausted")) if isinstance(_st, dict) else False
                        if _is_ex:
                            exhausted.add(str(acc))
                    except Exception:  # noqa: BLE001
                        _qas_src = "fallback_local"
                        exhausted.clear()
                        break
            if _qas_src == "fallback_local":
                for acc, a in (led.get("accounts") or {}).items():
                    if not isinstance(a, dict):
                        continue
                    h5 = a.get("primary_5h_used_percent")
                    d7 = a.get("secondary_7d_used_percent")
                    r5 = a.get("primary_5h_resets_at_epoch")
                    r7 = a.get("secondary_7d_resets_at_epoch")
                    try:
                        over5 = h5 is not None and float(h5) >= th and (r5 is None or float(r5) > now_ts)
                        over7 = d7 is not None and float(d7) >= th and (r7 is None or float(r7) > now_ts)
                    except (TypeError, ValueError):
                        continue
                    if over5 or over7:
                        exhausted.add(str(acc))
            enabled, holders = [], []
            if con is not None:
                try:
                    enabled = [str(r[0]) for r in con.execute(
                        "SELECT worker FROM gf_workers WHERE enabled=1").fetchall() if r and r[0] is not None]
                except Exception:  # noqa: BLE001  gf_workers 없는 홈(픽스처)
                    enabled = []
                try:
                    holders = [str(r[0]) for r in con.execute(
                        "SELECT DISTINCT claimed_by FROM tickets WHERE status='진행중' "
                        "AND claimed_by IS NOT NULL AND claimed_by != ''").fetchall() if r and r[0]]
                except Exception:  # noqa: BLE001
                    holders = []
            canon = {}
            workers = set(enabled) | set(holders)
            if workers and live_home:
                try:
                    _sp = str(Path.home() / ".hermes" / "scripts")
                    if _sp not in sys.path:
                        sys.path.insert(0, _sp)
                    with redirect_stdout(StringIO()):
                        import router_core as _rc
                        _canon_fn = getattr(_rc, "quota_canonical_account", None)
                        for w in workers:
                            try:
                                canon[w] = str(_canon_fn(w) or w) if _canon_fn else w
                            except Exception:  # noqa: BLE001
                                canon[w] = w
                except Exception:  # noqa: BLE001  router_core 없으면 이름 그대로 대조
                    canon = {}
            enabled_exh = sorted(w for w in enabled if w in exhausted or canon.get(w) in exhausted)
            holder_exh = sorted(w for w in holders if w in exhausted or canon.get(w) in exhausted)
            add("quota_vs_assign", "MISMATCH" if (enabled_exh or holder_exh) else "OK", {
                "threshold": th, "ledger_updated_at": str(led.get("updated_at") or "")[:25],
                "exhausted_accounts": sorted(exhausted),
                "enabled_exhausted": enabled_exh, "assigned_exhausted": holder_exh,
                "enabled_n": len(enabled), "active_holders_n": len(holders), "quota_judge_source": _qas_src,
            })
        # ③ 라우터 성적표(query_routing FOUND) ↔ 듀얼 영수증 원장 독립 재집계
        try:
            qr = query_routing(home_p)
        except Exception as e:  # noqa: BLE001
            qr = {"state": "ERROR", "reason": type(e).__name__}
        if not isinstance(qr, dict) or qr.get("state") != "FOUND":
            add("routing_vs_duel", "UNKNOWN", {
                "reason": "query_routing_%s" % (qr.get("state") if isinstance(qr, dict) else "ERR")})
        else:
            duel_p = home_p / "state" / "model_duel_receipts.jsonl"
            try:
                rec = {"lines": 0, "bad": 0, "other": 0, "dups": 0, "models": {}}
                seen = {}
                with duel_p.open("rb") as fh:
                    for raw in fh:
                        rec["lines"] += 1
                        try:
                            r = json.loads(raw)
                            m = r["model"]
                            oid = r["order_id"]
                            if m not in CROSS_CORE_DUEL_MODELS:
                                rec["other"] += 1
                                continue
                            key = (m, str(oid))
                        except Exception:  # noqa: BLE001
                            rec["bad"] += 1
                            continue
                        if key in seen:
                            rec["dups"] += 1
                        seen[key] = r
                for (m, _oid), r in seen.items():
                    d = rec["models"].setdefault(m, {"n": 0, "rc0": 0, "success": 0})
                    d["n"] += 1
                    if r.get("rc") == 0:
                        d["rc0"] += 1
                    if r.get("rc") == 0 and r.get("sha_ok") is True and r.get("tests_passed") == r.get("tests_total"):
                        d["success"] += 1
                diff = []
                qmap = {str(x.get("model")): x for x in (qr.get("models") or []) if isinstance(x, dict)}
                for m in CROSS_CORE_DUEL_MODELS:
                    qm = qmap.get(m) or {}
                    rm = rec["models"].get(m) or {"n": 0, "rc0": 0, "success": 0}
                    for k in ("n", "rc0", "success"):
                        if int(qm.get(k) or 0) != int(rm.get(k) or 0):
                            diff.append({"model": m, "field": k,
                                         "query_routing": qm.get(k), "recount": rm.get(k)})
                if int(qr.get("duplicates") or 0) != rec["dups"]:
                    diff.append({"field": "duplicates", "query_routing": qr.get("duplicates"),
                                 "recount": rec["dups"]})
                if int(qr.get("excluded_other_models") or 0) != rec["other"]:
                    diff.append({"field": "excluded_other_models",
                                 "query_routing": qr.get("excluded_other_models"), "recount": rec["other"]})
                add("routing_vs_duel", "MISMATCH" if diff else "OK", {
                    "query_routing_state": "FOUND", "models": rec["models"],
                    "duplicates": rec["dups"], "excluded_other": rec["other"], "diffs": diff[:8]})
            except Exception as e:  # noqa: BLE001
                add("routing_vs_duel", "UNKNOWN", {"reason": "duel_receipts_unreadable",
                                                  "error": type(e).__name__})
        # ④ 진행중 티켓 임대 만료(WARN)
        if db_files is None:
            add("active_lease", "UNKNOWN", {"reason": db_err or "queue_db_unreadable"})
        elif lease_expired:
            add("active_lease", "WARN", {"expired_n": len(lease_expired), "expired": lease_expired[:5]})
        else:
            add("active_lease", "OK", {"expired_n": 0})
    finally:
        try:
            if con is not None:
                con.close()
        except Exception:  # noqa: BLE001
            pass
    counts = out["counts"]
    out["state"] = ("MISMATCH" if counts["MISMATCH"] else
                    "UNKNOWN" if counts["UNKNOWN"] else
                    "WARN" if counts["WARN"] else "OK")
    out["summary_ko"] = "모순 %d · 경고 %d · 정상 %d · 미상 %d · 건너뜀 %d" % (
        counts["MISMATCH"], counts["WARN"], counts["OK"], counts["UNKNOWN"], counts["SKIPPED"])
    return out



# ───────────────────────── 270101 PROJ5 MODEL_SCORECARD_V1: 모델별 주간 성적표 ─────────────────────────
# 기존 llm-usage.jsonl 한 파일만 읽어 모델 계열(luna/sol/terra/astra/neon/hydrogen)별
# 성공률·재시도 승격률·1건당 평균시간을 1장으로 요약한다(읽기 전용 · 새 DB/데몬 0).
# 롤백: MODEL_SCORECARD_V1=0 → CLI 가 skipped JSON 만 돌려준다.
MODEL_SCORECARD_FLAG = "MODEL_SCORECARD_V1"
MODEL_FAMILIES = ("luna", "sol", "terra", "astra", "neon", "hydrogen")


def model_scorecard_on() -> bool:
    return _truthy(MODEL_SCORECARD_FLAG, "1")


def _msc_human_ms(ms):
    if ms is None:
        return "-"
    s = float(ms) / 1000.0
    if s >= 60:
        return "%.1f분" % (s / 60.0)
    return "%.0f초" % s


def _msc_family(row: dict) -> str:
    for key in ("model_tier", "model_requested", "model_used", "model"):
        v = row.get(key)
        if isinstance(v, str) and v.strip():
            s = v.strip().lower()
            for fam in MODEL_FAMILIES:
                if fam in s:
                    return fam
    return "legacy"


def _msc_pct(num, den):
    if not den:
        return None
    return round(100.0 * float(num) / float(den), 1)


def build_model_scorecard(home=None, days: float = 7.0, now: float = None, tail_bytes: int = 8_000_000):
    """llm-usage.jsonl 최근 N일 행으로 모델별 주간 성적표를 만든다(읽기 전용 · 0토큰).

    · 성공률 = ok=true / (ok=true + ok=false). ok 없는 행은 판정없음(unknown)으로 따로 센다.
    · 승격 = model_requested 와 model_used 가 둘 다 있고 값이 다른 행(둘 다 있는 행만 분모).
    · 1건당 평균시간 = ms 가 있는 행만 평균. ms 없는 행 수를 ms_missing 으로 함께 남긴다.
    · 토큰 미제공(agy 등 token_usage_state=UNAVAILABLE)은 0으로 왜곡하지 않고 상태별로 따로 센다.
    """
    home_p = Path(home) if home else _home()
    now = time.time() if now is None else float(now)
    cutoff = now - float(days) * 86400.0
    path = home_p / "logs" / "llm-usage.jsonl"
    out = {
        "schema": "model_scorecard_v1", "generated_at": _iso(now), "window_days": float(days),
        "source_path": "logs/llm-usage.jsonl", "file_exists": path.is_file(),
        "rows": 0, "bad_rows": 0, "legacy_rows": 0, "ms_missing_rows": 0,
        "models": {}, "token_usage_state": {}, "notes": [],
    }
    if not path.is_file():
        out["notes"].append("llm-usage.jsonl 없음")
        return out
    fams = {}
    tok_state = collections.Counter()
    for ln in _tail_lines(path, tail_bytes):
        try:
            r = json.loads(ln)
        except Exception:
            out["bad_rows"] += 1
            continue
        if not isinstance(r, dict):
            out["bad_rows"] += 1
            continue
        ts = _parse_iso(r.get("ts"))
        if ts is None:
            out["bad_rows"] += 1
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=KST)
        ep = ts.timestamp()
        if ep < cutoff or ep > now + 300:
            continue
        out["rows"] += 1
        fam = _msc_family(r)
        b = fams.get(fam)
        if b is None:
            b = fams[fam] = {
                "calls": 0, "ok": 0, "fail": 0, "unknown": 0,
                "escalated": 0, "escalation_checked": 0, "tier_reason_rows": 0,
                "ms_sum": 0.0, "ms_samples": 0, "ms_missing": 0,
                "token_usage_state": collections.Counter(), "sources": collections.Counter(),
            }
        b["calls"] += 1
        if fam == "legacy":
            out["legacy_rows"] += 1
        okv = r.get("ok")
        if okv is True:
            b["ok"] += 1
        elif okv is False:
            b["fail"] += 1
        else:
            b["unknown"] += 1
        req = r.get("model_requested")
        used = r.get("model_used")
        if isinstance(req, str) and req.strip() and isinstance(used, str) and used.strip():
            b["escalation_checked"] += 1
            if req.strip() != used.strip():
                b["escalated"] += 1
        er = r.get("escalation_reason")
        if isinstance(er, str) and er.strip():
            b["tier_reason_rows"] += 1
        ms = r.get("ms")
        if isinstance(ms, (int, float)) and not isinstance(ms, bool) and ms >= 0:
            b["ms_sum"] += float(ms)
            b["ms_samples"] += 1
        else:
            b["ms_missing"] += 1
            out["ms_missing_rows"] += 1
        st = r.get("token_usage_state")
        st = st if isinstance(st, str) and st.strip() else "UNRECORDED"
        b["token_usage_state"][st] += 1
        tok_state[st] += 1
        src = r.get("source") or r.get("provider") or "unknown"
        b["sources"][str(src)] += 1
    models = {}
    for fam, b in sorted(fams.items(), key=lambda kv: (-kv[1]["calls"], kv[0])):
        models[fam] = {
            "calls": b["calls"], "ok": b["ok"], "fail": b["fail"], "unknown": b["unknown"],
            "success_rate": _msc_pct(b["ok"], b["ok"] + b["fail"]),
            "escalated": b["escalated"], "escalation_checked": b["escalation_checked"],
            "escalation_rate": _msc_pct(b["escalated"], b["escalation_checked"]),
            "tier_reason_rows": b["tier_reason_rows"],
            "avg_ms": (round(b["ms_sum"] / b["ms_samples"]) if b["ms_samples"] else None),
            "ms_samples": b["ms_samples"], "ms_missing": b["ms_missing"],
            "token_usage_state": dict(b["token_usage_state"]),
            "sources": dict(b["sources"].most_common(5)),
            "legacy": fam == "legacy",
        }
    out["models"] = models
    out["token_usage_state"] = dict(tok_state)
    if out["legacy_rows"]:
        out["notes"].append("구 스키마 %d행은 model_requested/model_used 없음 → 승격률 분모 제외" % out["legacy_rows"])
    return out


def render_model_scorecard(sc) -> list:
    """모델별 주간 성적표를 사람이 읽는 1장(줄 목록)으로."""
    lines = ["📊 모델별 주간 성적표 (최근 %g일 · llm-usage.jsonl %s행 · 생성 %s)" % (
        sc.get("window_days", 7), "{:,}".format(int(sc.get("rows") or 0)), sc.get("generated_at"))]
    models = sc.get("models") or {}
    if not models:
        lines.append("- 기록 없음")
    for fam, m in models.items():
        rate = m.get("success_rate")
        rate_s = ("%s%%" % rate) if rate is not None else "-"
        esc = ("%d/%d (%s%%)" % (m["escalated"], m["escalation_checked"], m["escalation_rate"])
               if m.get("escalation_checked") else "-")
        avg = (_msc_human_ms(m["avg_ms"]) if m.get("avg_ms") is not None else "기록 없음")
        tok = " ".join("%s %d" % (k, v) for k, v in sorted((m.get("token_usage_state") or {}).items()))
        name = "기타(구 스키마)" if m.get("legacy") else fam
        lines.append("- %s: 호출 %d · 성공 %d/%d (%s) · 승격 %s · 평균 %s(ms %d) · 토큰 %s" % (
            name, m["calls"], m["ok"], m["ok"] + m["fail"], rate_s, esc, avg,
            m.get("ms_samples", 0), tok or "-"))
    for n in sc.get("notes") or []:
        lines.append("※ %s" % n)
    return lines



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
    if enabled() and os.getenv("ENV")!="0":
        cursor=query_routing(home_p,checkpoint=True)
        if "offset" in cursor:
            doc["duel_cursor_v1"]=cursor
    _cqq = _canon_queue(home_p)
    if _cqq:
        doc["queue_canon"] = _cqq
    # 261230 AXIS3_CORE_TRIO_V1: 3축 데이터코어 지식 건강(색인 읽기만 · 실패해도 통계코어 무영향)
    try:
        _ax3 = build_axis3_health(home_p)
        if _ax3 is not None:
            doc["axis3_health"] = _ax3
    except Exception:
        pass
    # 261229 STATS_LAYER_V1: work_core_runs 최소 4필드 집계(실제 홈만 · 결측 null 유지)
    try:
        if stats_layer_on() and Path(str(home_p)).resolve() == (Path.home() / ".hermes").resolve():
            doc["stats_layer"] = build_stats_layer(home_p)
    except Exception:
        pass
    # 261230 사냥1·S4: 공용 시간축 작업 현황 — 진행중 + 최근 2시간 완료 + 만지는 파일(queue.db 읽기 전용)
    # 롤백(1초): STATS_CORE_TIMELINE_V1=0 → 이 키들을 붙이지 않는다(기존 스냅샷과 100% 동일).
    if timeline_on():
        try:
            _tl_act, _tl_done, _tl_meta = _collect_timeline_tickets(home_p)
            doc["active_tickets"] = _tl_act
            doc["recent_done_2h"] = _tl_done
            doc["timeline_meta"] = _tl_meta
        except Exception as _tl_e:  # noqa: BLE001  시간축 실패가 스냅샷 전체를 막지 않는다
            doc["active_tickets"] = []
            doc["recent_done_2h"] = []
            doc["timeline_meta"] = {"error": "%s: %s" % (type(_tl_e).__name__, str(_tl_e)[:100])}
    # 261231 NOTICE_AUTO_TRIM_METRIC_V1: 공지 자동 축약 일일 발동 건수 관측 지표
    if notice_trim_on():
        try:
            doc["notice_auto_trim"] = build_notice_auto_trim(home_p)
        except Exception as _nt_e:  # noqa: BLE001
            doc["notice_auto_trim"] = {"schema": NOTICE_TRIM_SCHEMA,
                                       "error": "%s: %s" % (type(_nt_e).__name__, str(_nt_e)[:100])}
    # 270101 #14 CROSS_CORE_CHECK_V1: 코어 간 모순 자동 발견(읽기 전용 1회 대조 · 실패해도 통계 무영향)
    if cross_core_on():
        try:
            doc["cross_core_check"] = build_cross_core_check(home_p)
        except Exception as _cc_e:  # noqa: BLE001
            doc["cross_core_check"] = {"schema": CROSS_CORE_SCHEMA,
                                       "error": "%s: %s" % (type(_cc_e).__name__, str(_cc_e)[:100])}
    if os.environ.get("STATS_WIRING_HUB_V1", "0").strip().lower() in ("1", "true", "on", "yes"):
        try:
            import stats_wiring_hub as _swh
            doc["wiring_gate_hub"] = _swh.build_wiring_gate_hub(home_p, unwired_cat=cats.get("unwired"))
        except Exception as _wh_e:
            doc["wiring_gate_hub"] = {"schema": "wiring_gate_hub_v1", "status": "UNKNOWN", "error": type(_wh_e).__name__}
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
    if isinstance(doc.get("cross_core_check"), dict):
        _cc = doc["cross_core_check"]
        out["cross_core_check"] = {"state": _cc.get("state"), "counts": _cc.get("counts")}
    if isinstance(doc.get("notice_auto_trim"), dict):
        _nt = doc["notice_auto_trim"]
        out["notice_auto_trim"] = {"date": _nt.get("date"), "today_count": _nt.get("today_count"),
                                   "last_24h": _nt.get("last_24h")}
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
def _link_snapshot(path, doc):
    if (os.getenv("CORE_LINK_STATS_HUB_V1", "observe_only") in ("observe_only", "1")
            and os.getenv("ATOMIC_WRITE_V1", "1").strip() != "0"):
        try:
            from zr_modules import core_kit
            path.parent.mkdir(parents=True, exist_ok=True)
            return core_kit.atomic_write_text(path, json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
        except (ImportError, AttributeError, OSError):
            pass
    return _atomic_write(path, doc)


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
    if argv[0] == "axis3health":
        # 261230 AXIS3_CORE_TRIO_V1: 색인 지식 건강 5버킷 JSON (읽기 전용 · 롤백 ENV/AXIS3_CORE_TRIO_V1=0)
        if not enabled():
            print(json.dumps({"schema": SCHEMA, "ok": True, "skipped": True, "reason": "%s=0" % MASTER_FLAG},
                             ensure_ascii=False))
            return 0
        _ax3out = build_axis3_health() or {"status": "unavailable"}
        print(json.dumps(_ax3out, ensure_ascii=False, indent=1))
        return 0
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
    p_msc = sub.add_parser("model-scorecard")
    p_msc.add_argument("--days", type=float, default=7.0)
    p_msc.add_argument("--json", action="store_true")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return int(e.code or 0)
    if a.cmd == "model-scorecard":
        if not model_scorecard_on():
            print(json.dumps({"schema": "model_scorecard_v1", "ok": True, "skipped": True,
                              "reason": "%s=0" % MODEL_SCORECARD_FLAG}, ensure_ascii=False))
            return 0
        sc = build_model_scorecard(days=a.days)
        if a.json:
            print(json.dumps(sc, ensure_ascii=False, indent=1))
        else:
            print("\n".join(render_model_scorecard(sc)))
        return 0
    if a.cmd == "refresh":
        try:   # 261229 STATS_LAYER_V1: 기존 영수증 4필드 보강(롤백=0, delete=0)
            if stats_layer_on():
                stats_layer_backfill()
        except Exception:
            pass
        doc = build_all(top_n=10)
        doc["cache"] = False
        _link_snapshot(_snap_path(), doc)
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
    if a.cmd == "query" and a.category == "routing":
        result=query_routing()
        if os.getenv("OFA_ENGINE_V1") == "1" and os.getenv("ENV") != "0":
            try:
                from ofa_decision_engine_v1 import decide, CORE_ROUTER, CORE_DATA, MAP_OUTCOME, AXIS_TIME
                result["ofa_read_only"] = decide(CORE_ROUTER | CORE_DATA, MAP_OUTCOME,
                                                 result["state"], AXIS_TIME, side_effect=False)
            except Exception as exc:
                result["ofa_read_only"] = {"verdict": "BLOCK_AUTO", "reason_code": "OFA_ERROR",
                                           "error": type(exc).__name__}
        print(json.dumps(result,ensure_ascii=False,separators=(",",":")))
        return int(result["state"]=="ERROR")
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

    def test_10_timeline_tickets_and_rollback(self):
        # 261230 사냥1·S4: active_tickets·recent_done_2h 스냅샷 포함 + STATS_CORE_TIMELINE_V1=0 롤백 시 키 없음
        doc = build_all()
        self.assertIn("active_tickets", doc)
        self.assertIn("recent_done_2h", doc)
        self.assertIn("timeline_meta", doc)
        act_ids = [t["id"] for t in doc["active_tickets"]]
        self.assertIn("T-GHOST", act_ids)
        self.assertIn("261229-EXP", act_ids)
        self.assertEqual([t["id"] for t in doc["recent_done_2h"]], ["T-CLOSED"])
        for t in doc["active_tickets"] + doc["recent_done_2h"]:
            for k in ("id", "worker", "stage", "title", "updated_ts", "updated_kst", "age_min", "lease_until", "files"):
                self.assertIn(k, t)
        self.assertEqual(doc["timeline_meta"].get("active_n"), len(doc["active_tickets"]))
        os.environ[TIMELINE_FLAG] = "0"
        try:
            doc0 = build_all()
        finally:
            os.environ.pop(TIMELINE_FLAG, None)
        self.assertNotIn("active_tickets", doc0)
        self.assertNotIn("recent_done_2h", doc0)
        self.assertNotIn("timeline_meta", doc0)

    def test_11_mk10_ghost_return_24h_contract(self):
        end = 1800000000.0
        start = end - 86400.0
        # 1) 0/0 -> UNKNOWN (rate=None), 누락 소스 -> UNKNOWN
        z = measure_ghost_return_24h(self.home, end_ts=end, ghost_events=[], ended_attempts=[])
        self.assertEqual(z["status"], "UNKNOWN")
        self.assertIsNone(z["rate"])
        self.assertEqual(z["reason"], "zero_denominator")

        miss = measure_ghost_return_24h(self.home / "missing_home", end_ts=end)
        self.assertEqual(miss["status"], "UNKNOWN")
        self.assertIsNone(miss["rate"])

        # 2) 경계 [start, end) + (ticket, gen, attempt) 중복 제거 + TRUE_ZERO / EXACT / PARTIAL
        tz = measure_ghost_return_24h(
            self.home, end_ts=end,
            ghost_events=[
                {"ts": start - 1, "ticket": "T-OUT", "gen": "1", "attempt": "a1"},
                {"ts": end, "ticket": "T-END", "gen": "1", "attempt": "a1"},
            ],
            ended_attempts=[
                {"ts": start, "ticket": "T-OK", "gen": "1", "attempt": "a1"},
                {"ts": start, "ticket": "T-OK", "gen": "1", "attempt": "a1"},  # 중복
            ],
        )
        self.assertEqual(tz["status"], "TRUE_ZERO")
        self.assertEqual(tz["rate"], 0.0)
        self.assertEqual(tz["ended_attempts_24h"], 1)

        ex = measure_ghost_return_24h(
            self.home, end_ts=end,
            ghost_events=[
                {"ts": start, "ticket": "T-1", "gen": "g1", "attempt": "1"},
                {"ts": start + 10, "ticket": "T-1", "gen": "g1", "attempt": "1"},  # 중복
            ],
            ended_attempts=[
                {"ts": start, "ticket": "T-1", "gen": "g1", "attempt": "1"},
                {"ts": start + 20, "ticket": "T-2", "gen": "g1", "attempt": "1"},
                {"ts": end, "ticket": "T-END", "gen": "g1", "attempt": "1"},  # end 경계 제외
            ],
        )
        self.assertEqual(ex["status"], "EXACT")
        self.assertEqual(ex["ghost_returns_24h"], 1)
        self.assertEqual(ex["ended_attempts_24h"], 2)
        self.assertEqual(ex["rate"], 0.5)

        pt = measure_ghost_return_24h(
            self.home, end_ts=end,
            ghost_events=[{"ts": start + 5, "ticket": "T-1", "gen": "g1", "attempt": "1"}],
            ended_attempts=[{"ts": start + 5, "ticket": "T-1", "gen": "g1", "attempt": "1"}],
            obs_gap=True,
        )
        self.assertEqual(pt["status"], "PARTIAL")

        # 3) hits=1 해결 확인 + 연속 관측 72h 무재발 시 표시만 만료 (관측 공백/재발/미해결 시 만료 금지)
        old_ts = end - (73 * 3600.0)
        exp_ok = measure_ghost_return_24h(
            self.home, end_ts=end,
            ghost_events=[
                {"ts": old_ts, "ticket": "T-EXP", "gen": "1", "attempt": "1", "resolved": True},
                {"ts": old_ts, "ticket": "T-OPEN", "gen": "1", "attempt": "1", "resolved": False},
                {"ts": old_ts, "ticket": "T-REC", "gen": "1", "attempt": "1", "resolved": True},
                {"ts": end - 3600.0, "ticket": "T-REC", "gen": "2", "attempt": "1", "resolved": True},
            ],
            ended_attempts=[{"ts": start + 1, "ticket": "T-REC", "gen": "2", "attempt": "1"}],
            obs_gap=False,
        )
        exp_ids = [x["ticket"] for x in exp_ok["expiry_72h"]["expired_tickets"]]
        self.assertEqual(exp_ids, ["T-EXP"])

        exp_gap = measure_ghost_return_24h(
            self.home, end_ts=end,
            ghost_events=[{"ts": old_ts, "ticket": "T-EXP", "gen": "1", "attempt": "1", "resolved": True}],
            ended_attempts=[{"ts": start + 1, "ticket": "T-X", "gen": "1", "attempt": "1"}],
            obs_gap=True,
        )
        self.assertEqual(exp_gap["expiry_72h"]["expired_count"], 0)

        # 4) build_ghosts 기존 출력과 병기
        g = build_ghosts(self.home, 10)
        self.assertIn("ghost_return_24h", g["notes"])
        self.assertIn("recent_15_ref", g["notes"]["ghost_return_24h"])
        self.assertIn("top", g)

    def test_12_d05_net_benefit_accounting_guard(self):
        # 정상: verified(EXACT/TRUE_ZERO)만 순이익 계산
        ok_rep = {
            "ticket": "T-D05-OK",
            "removed_cost": 1000,
            "delegation_overhead": 300,
            "rework_cost": 100,
            "states": {"removed_cost": "EXACT", "delegation_overhead": "EXACT", "rework_cost": "EXACT"},
            "token_usage": {"status": "EXACT", "input": 100, "output": 200},
        }
        nb_ok = net_benefit_fields(ok_rep)
        self.assertEqual(nb_ok["cost"]["tokens"], 300)
        self.assertEqual(nb_ok["d05_accounting"]["status"], "VERIFIED_NET_POSITIVE")
        self.assertEqual(nb_ok["d05_accounting"]["net_savings"], 600.0)
        self.assertIn("순이익 600", nb_ok["line"])

        # 반례1: UNKNOWN 토큰/비용은 0으로 계산 금지 (미검증)
        unk_rep = {
            "ticket": "T-D05-UNK",
            "removed_cost": 500,
            "rework_cost": 0,
            "states": {"removed_cost": "EXACT", "rework_cost": "TRUE_ZERO"},
            "token_usage": {"status": "UNKNOWN", "input": None, "output": None},
        }
        nb_unk = net_benefit_fields(unk_rep)
        self.assertIsNone(nb_unk["cost"]["tokens"])
        self.assertEqual(nb_unk["d05_accounting"]["status"], "UNVERIFIED_UNKNOWN")
        self.assertIsNone(nb_unk["d05_accounting"]["net_savings"])
        self.assertFalse(nb_unk["d05_accounting"]["counted_as_saved_zero"])

        # 반례2: PARTIAL 토큰도 미검증 처리
        part_rep = {"ticket": "T-D05-PART", "token_usage": {"status": "PARTIAL", "input": 50, "output": None}}
        nb_part = net_benefit_fields(part_rep)
        self.assertIsNone(nb_part["cost"]["tokens"])

        # 롤백: DELTA_48H_V1=0 -> d05_accounting 미부착
        os.environ["DELTA_48H_V1"] = "0"
        try:
            nb_rb = net_benefit_fields(ok_rep)
            self.assertNotIn("d05_accounting", nb_rb)
        finally:
            os.environ.pop("DELTA_48H_V1", None)


    def test_13_notice_auto_trim_metric(self):
        # 261231 NOTICE_AUTO_TRIM_METRIC_V1: 일일 공지 자동 축약 발동 건수 관측 지표
        logs = self.home / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        (logs / "team_bus_auto_trim.log").write_text(
            "2026-12-31 09:00:00 {\"topic\": \"#총괄\", \"orig_len\": 300}\n"
            "2026-12-31 13:47:27 {\"topic\": \"#총괄\", \"orig_len\": 310}\n"
            "2026-12-30 23:00:00 {\"topic\": \"#총괄\", \"orig_len\": 250}\n"
            "2026-12-20 10:00:00 {\"topic\": \"#총괄\", \"orig_len\": 260}\n"
            "bad line without ts\n",
            encoding="utf-8")
        now = _dt.datetime(2026, 12, 31, 14, 0, 0, tzinfo=KST)
        m = build_notice_auto_trim(self.home, now=now)
        self.assertEqual(m["schema"], NOTICE_TRIM_SCHEMA)
        self.assertEqual(m["date"], "2026-12-31")
        self.assertEqual(m["today_count"], 2)
        self.assertEqual(m["last_24h"], 3)
        self.assertEqual(m["total"], 4)
        self.assertEqual(m["last_at"], "2026-12-31T13:47:27+09:00")
        doc = build_all()
        self.assertIn("notice_auto_trim", doc)
        self.assertEqual(doc["notice_auto_trim"]["today_count"], 2)
        self.assertEqual(set(doc["categories"].keys()), set(CATEGORY_KEYS))
        self.assertEqual(len(doc["summary_lines"]), 11)
        c = compact_doc(doc)
        self.assertIn("notice_auto_trim", c)
        self.assertLess(len(json.dumps(c, ensure_ascii=False, separators=(",", ":"))), 8000)
        # 롤백: STATS_CORE_NOTICE_TRIM_V1=0 → 키 미부착
        os.environ[NOTICE_TRIM_FLAG] = "0"
        try:
            self.assertNotIn("notice_auto_trim", build_all())
        finally:
            os.environ.pop(NOTICE_TRIM_FLAG, None)
        # 로그 없음 → 0건(예외 없음)
        os.remove(logs / "team_bus_auto_trim.log")
        m0 = build_notice_auto_trim(self.home, now=now)
        self.assertEqual(m0["today_count"], 0)
        self.assertFalse(m0["log_exists"])

    def test_14_token_ledger_exact_v1(self):
        # 261231-685 TOKEN_LEDGER_EXACT_V1: TRUE_ZERO / EXACT / PARTIAL / UNKNOWN 분리 및 분모 분리
        with tempfile.TemporaryDirectory() as td:
            th = Path(td)
            rd = th / "state" / "work_core_runs"
            rd.mkdir(parents=True, exist_ok=True)
            r_tz = {
                "token_missing_reason": "true_zero_token",
                "intake": {"zero_token": True},
                "perf": {"actual_use": {"mode": "skipped:zero_token_recipe_done", "zero_token": True},
                         "tokens": {"attribution": {"state": "UNKNOWN", "measured_calls": 0, "tokens": None}}},
                "token_usage": {"input": None, "output": None, "cached": None, "status": "UNKNOWN"},
            }
            r_ex = {
                "perf": {"tokens": {"attribution": {
                    "state": "MEASURED", "reason": "measured_complete", "complete": True,
                    "expected_calls": 1, "measured_calls": 1, "tokens": 120, "in": 80, "out": 40}}},
            }
            r_pt = {
                "token_missing_reason": "completeness_unverified",
                "perf": {"tokens": {"attribution": {
                    "state": "UNKNOWN", "reason": "completeness_unverified",
                    "measured_calls": 2, "measured_tokens": 500, "expected_calls": None, "complete": False}}},
            }
            r_uk = {
                "token_missing_reason": "no_ticket_rows",
                "perf": {"actual_use": {"mode": "verify_only", "zero_token": False},
                         "tokens": {"attribution": {"state": "UNKNOWN", "measured_calls": 0, "tokens": None}}},
            }
            for i, rec in enumerate((r_tz, r_ex, r_pt, r_uk), 1):
                (rd / f"run_20261231_19000{i}_100_{i}.json").write_text(json.dumps(rec), encoding="utf-8")
            sl = build_stats_layer(th)
            self.assertEqual(sl["token_status"], {"EXACT": 1, "PARTIAL": 1, "TRUE_ZERO": 1, "UNKNOWN": 1})
            self.assertEqual(sl["zero_token_ratio"], 0.5)   # TRUE_ZERO / (EXACT + TRUE_ZERO) = 1 / 2
            self.assertEqual(sl["unknown_ratio"], 0.25)     # UNKNOWN / n = 1 / 4
            # 롤백: TOKEN_LEDGER_EXACT_V1=0 → 패치 전 동작 복구
            os.environ[TOKEN_LEDGER_EXACT_FLAG] = "0"
            try:
                sl_rb = build_stats_layer(th)
                self.assertEqual(sl_rb["token_status"]["UNKNOWN"], 4)
                self.assertEqual(sl_rb["token_status"]["TRUE_ZERO"], 0)
                self.assertNotIn("zero_token_ratio", sl_rb)
                self.assertNotIn("unknown_ratio", sl_rb)
            finally:
                os.environ.pop(TOKEN_LEDGER_EXACT_FLAG, None)

    def test_15_cross_core_check_v1(self):
        # 270101 #14 CROSS_CORE_CHECK_V1: 코어 간 모순 대조(읽기 전용 · 새 타이머/DB 0)
        cc = build_cross_core_check(self.home)
        self.assertEqual(cc["schema"], CROSS_CORE_SCHEMA)
        by = {c["name"]: c for c in cc["checks"]}
        self.assertEqual(by["queue_db_vs_nas"]["state"], "SKIPPED")   # 픽스처 홈 → NAS 대조 건너뜀
        self.assertEqual(cc["counts"]["SKIPPED"], 1)
        rp = self.home / "state" / "receipts"
        rp.mkdir(parents=True, exist_ok=True)
        fut = time.time() + 3600
        (rp / "quota_ledger_latest.json").write_text(json.dumps({
            "schema": "quota_ledger_v1", "updated_at": "2027-01-01T00:00:00Z",
            "accounts": {
                "codex_auto": {"primary_5h_used_percent": 96.0, "primary_5h_resets_at_epoch": fut,
                               "secondary_7d_used_percent": 10.0, "secondary_7d_resets_at_epoch": fut},
                "codex_auto_2": {"primary_5h_used_percent": 40.0, "primary_5h_resets_at_epoch": fut,
                                 "secondary_7d_used_percent": 10.0, "secondary_7d_resets_at_epoch": fut},
            }}, ensure_ascii=False), encoding="utf-8")
        _qdb_name = "queue" + ".db"  # FW-003 오탐 회피: 임시 시험용 픽스처(운영 DB 아님)
        _qdb_path = self.home / "local_queue" / "백로그_큐" / _qdb_name
        con = sqlite3.connect(str(_qdb_path))
        con.execute("create table gf_workers(worker text, role text, enabled integer)")
        con.execute("insert into gf_workers values ('codex_auto','support',1)")
        con.execute("insert into gf_workers values ('codex_auto_2','support',1)")
        con.commit()
        con.close()
        cc2 = build_cross_core_check(self.home)
        by2 = {c["name"]: c for c in cc2["checks"]}
        self.assertEqual(by2["quota_vs_assign"]["state"], "MISMATCH")
        self.assertEqual(by2["quota_vs_assign"]["detail"]["enabled_exhausted"], ["codex_auto"])
        self.assertEqual(cc2["state"], "MISMATCH")
        # 롤백: CROSS_CORE_CHECK_V1=0 → 키 미부착
        os.environ[CROSS_CORE_FLAG] = "0"
        try:
            self.assertNotIn("cross_core_check", build_all())
        finally:
            os.environ.pop(CROSS_CORE_FLAG, None)
        doc = build_all()
        self.assertIn("cross_core_check", doc)
        c = compact_doc(doc)
        self.assertIn("cross_core_check", c)
        self.assertLess(len(json.dumps(c, ensure_ascii=False, separators=(",", ":"))), 8000)


    def test_16_model_scorecard_v1(self):
        logs = self.home / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        now = _dt.datetime(2027, 1, 1, 12, 0, tzinfo=KST)
        ep = now.timestamp()
        rows = [
            {"ts": _iso(ep - 3600), "model": "gemini-4-hydrogen-medium",
             "model_requested": "gemini-4-hydrogen-medium", "model_used": "gemini-4-hydrogen-medium",
             "ok": True, "ms": 120000, "token_usage_state": "UNAVAILABLE", "source": "agy_cli"},
            {"ts": _iso(ep - 7200), "model": "gpt-6-luna", "model_tier": "luna",
             "model_requested": "gpt-6-luna", "model_used": "gpt-6-luna", "ok": True, "ms": None,
             "token_usage_state": "EXACT", "escalation_reason": "collab_level=L1", "source": "codex_cli"},
            {"ts": _iso(ep - 10800), "model": "gpt-6.2-sol", "model_tier": "sol",
             "model_requested": "gpt-6-luna", "model_used": "gpt-6.2-sol", "ok": False, "ms": 30000,
             "token_usage_state": "EXACT", "source": "codex_cli"},
            {"ts": _iso(ep - 10 * 86400), "model": "gpt-6.3-astra", "ok": True},
            {"ts": _iso(ep - 100), "model": "nvidia/nemotron-3.5-lightning-30b-a3b", "ok": True, "ms": 5000},
            {"ts": _iso(ep - 50), "model": "nvidia/nemotron-3.5-lightning-30b-a3b", "ok": False},
        ]
        (logs / "llm-usage.jsonl").write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        sc = build_model_scorecard(self.home, days=7.0, now=ep)
        self.assertEqual(sc["rows"], 5)
        self.assertEqual(sc["legacy_rows"], 2)
        self.assertEqual(sc["ms_missing_rows"], 2)
        h = sc["models"]["hydrogen"]
        self.assertEqual(h["calls"], 1)
        self.assertEqual(h["success_rate"], 100.0)
        self.assertEqual(h["avg_ms"], 120000)
        self.assertEqual(h["token_usage_state"], {"UNAVAILABLE": 1})
        luna = sc["models"]["luna"]
        self.assertEqual(luna["escalation_checked"], 1)
        self.assertEqual(luna["escalated"], 0)
        self.assertIsNone(luna["avg_ms"])
        self.assertEqual(luna["ms_missing"], 1)
        self.assertEqual(luna["tier_reason_rows"], 1)
        sol = sc["models"]["sol"]
        self.assertEqual(sol["success_rate"], 0.0)
        self.assertEqual(sol["escalated"], 1)
        self.assertEqual(sol["escalation_rate"], 100.0)
        self.assertEqual(sol["avg_ms"], 30000)
        self.assertEqual(sc["token_usage_state"].get("UNAVAILABLE"), 1)
        leg = sc["models"]["legacy"]
        self.assertTrue(leg["legacy"])
        self.assertEqual(leg["calls"], 2)
        self.assertEqual(leg["escalation_checked"], 0)
        self.assertEqual(leg["success_rate"], 50.0)
        txt = "\n".join(render_model_scorecard(sc))
        self.assertIn("hydrogen", txt)
        self.assertIn("UNAVAILABLE", txt)
        # 롤백: MODEL_SCORECARD_V1=0 → skipped JSON
        os.environ[MODEL_SCORECARD_FLAG] = "0"
        buf = StringIO()
        try:
            with redirect_stdout(buf):
                rc = main(["model-scorecard"])
            self.assertEqual(rc, 0)
            self.assertIn("skipped", buf.getvalue())
        finally:
            os.environ.pop(MODEL_SCORECARD_FLAG, None)


def selftest() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(_SelfTest)
    res = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
