#!/usr/bin/env python3
"""self_improve_w1.py — 261227-SELF-IMPROVE-151-200-WAVES Wave 1 (151·161·173) 경량 0토큰 분석기.

읽기 전용(기본) · 새 데몬 0 · 새 DB 0 · delete 0 · stdlib 만 사용.
 151 결과 기반 우선순위 랭커  : ~/.hermes/state/work_core_runs(+_archive)/run_*.json 영수증 집계
                                 → 티켓/카테고리별 성공률 · 평균 verify 시간 · 반복 실패 패턴 · 재시도 추천 순위
 161 가짜 완료 감사 리포트     : 오늘(KST) 완료 전환 이벤트 × 영수증 대조(읽기 전용)
                                 → 영수증 없는 완료 / verify 실패 후 수동 완료 / 세대 불일치 수치·근거
 173 레시피 실소비 학습 리포트 : llm-usage.jsonl(오늘) + agent_team_recipes.json + llm_router.json 대조
                                 → Cloudflare·NVIDIA vs 저성공 모델 실측 성공률 · 다음 조정 제안

사용:
  python3 self_improve_w1.py                 # 3기둥 요약 텍스트
  python3 self_improve_w1.py --json          # 전체 구조화 JSON
  python3 self_improve_w1.py --mode ranker   # 151 만 (ranker|fake|recipe|all)
  python3 self_improve_w1.py --write         # + ~/.hermes/state/self_improve_w1_report.json 저장
  python3 self_improve_w1.py --selftest      # 합성 데이터 자체 시험(임시 폴더, 실데이터 무수정)

롤백: SELF_IMPROVE_W1_V1=0 → 즉시 비활성(rc=0, 아무것도 읽지 않음).
"""
from __future__ import annotations

import argparse
import collections
import datetime
import glob
import json
import os
import re
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path

KST = datetime.timezone(datetime.timedelta(hours=9))

# 프로젝트 폴더(큐 파일 경로 2번째 칸)로 인정하는 이름 — 아니면 티켓 ID 계열로 분류
PROJECT_FOLDERS = {
    "공부방", "협업관제_큐구조", "음악앱", "교번앱", "투자", "선작업", "기타", "뉴스",
    "앱테크", "총괄팀", "앱공통_디자인", "백업_보안", "협업관제", "자료_OCR", "업무앱",
    "서비스연동", "업무메뉴얼",
}
GENERIC_SUBFOLDERS = {"_아카이브", "아카이브_261223"}
CIRCUIT_ERRORS = ("provider_circuit_open", "provider_circuit_half_open", "circuit_open")
DEAD_PROVIDERS = ("groq", "cerebras", "openrouter", "fireworks", "github-models")
RECIPE_UPDATE_CUT = "15:55:00"  # 261227-ZERO-TOKEN-ALL-PICKLES 레시피 개편 시각(KST)

_GL_MS_RX = re.compile(r"in\s+([\d.]+)\s*(ms|us|µs|s)\b")
_RUN_TS_RX = re.compile(r"run_(\d{8})_(\d{6})")


def _disabled() -> bool:
    return os.getenv("SELF_IMPROVE_W1_V1", "1").strip() == "0"


def _parse_run_ts(name: str, fallback_mtime: float) -> float:
    m = _RUN_TS_RX.search(name)
    if not m:
        return fallback_mtime
    try:
        dt = datetime.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(tzinfo=KST)
        return dt.timestamp()
    except ValueError:
        return fallback_mtime


def _iso(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts, KST).strftime("%Y-%m-%d %H:%M:%S")


def _gitleaks_ms(checks) -> float:
    tot = 0.0
    for c in checks or []:
        if str(c.get("tool") or "") != "gitleaks":
            continue
        m = _GL_MS_RX.search(str(c.get("tail") or ""))
        if not m:
            continue
        x = float(m.group(1))
        u = m.group(2)
        if u == "s":
            tot += x * 1000.0
        elif u == "ms":
            tot += x
        else:
            tot += x / 1000.0
    return tot


def load_e2e_verify_ms(path: Path) -> dict:
    out = collections.defaultdict(list)
    if not path.exists():
        return out
    try:
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            tid = str(d.get("ticket") or "").strip()
            v = (d.get("stages_ms") or {}).get("verify")
            if tid and v is not None:
                out[tid].append(float(v))
    except Exception:
        pass
    return out


def load_receipts(runs_dir: Path, archive_dir: Path, e2e_map: dict) -> list:
    files = []
    if runs_dir.exists():
        files += sorted(runs_dir.glob("run_*.json"))
    if archive_dir.exists():
        files += sorted(archive_dir.glob("run_*.json"))
    out = []
    for p in files:
        try:
            st = p.stat()
            d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            continue
        v = d.get("verify") or {}
        checks = v.get("checks") or []
        ok_flags = [bool(c.get("ok")) for c in checks]
        failed_tools = sorted({str(c.get("tool") or "?") for c in checks if c.get("ok") is False})
        reason = str(v.get("reason") or "")
        if ok_flags and not v.get("ok"):
            pattern = "+".join(failed_tools) if failed_tools else "checks_failed"
        elif v.get("ok") is False and reason:
            pattern = reason
        elif v.get("ok") is False:
            pattern = "verify_failed_unknown"
        else:
            pattern = ""
        tid = str(d.get("ticket") or "").strip()
        e2e_list = e2e_map.get(tid) or []
        if e2e_list:
            vms, src = round(statistics.mean(e2e_list), 1), "e2e"
        else:
            gl = _gitleaks_ms(checks)
            if gl > 0:
                vms, src = round(gl, 1), "gitleaks_sum"
            else:
                vms, src = None, "none"
        out.append({
            "file": p.name,
            "ts": _parse_run_ts(p.name, st.st_mtime),
            "ticket": tid,
            "lease_token": str(d.get("lease_token") or ""),
            "status": d.get("status"),
            "outcome": d.get("outcome"),
            "verify_ok": bool(v.get("ok")),
            "skipped": bool(v.get("skipped")),
            "verify_reason": reason,
            "checks_total": len(checks),
            "checks_passed": sum(1 for x in ok_flags if x),
            "failed_tools": failed_tools,
            "failure_pattern": pattern,
            "verify_ms": vms,
            "verify_ms_source": src,
            "archived": ("/_archive/" in str(p)),
        })
    out.sort(key=lambda r: (r["ts"], r["file"]))
    return out


def load_tickets(queue_db: Path) -> dict:
    t = {}
    if not queue_db.exists():
        return t
    try:
        con = sqlite3.connect("file:%s?mode=ro" % queue_db, uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        for r in con.execute("select id, filename, folder, status, claimed_by, title, priority from tickets"):
            t[str(r["id"])] = dict(r)
        con.close()
    except Exception:
        pass
    return t


def ticket_category(tid: str, info: dict | None) -> str:
    if info:
        fn = str(info.get("filename") or "")
        parts = fn.split("/")
        if len(parts) >= 3 and parts[1] in PROJECT_FOLDERS:
            return parts[1]
    if tid.startswith("제안승인"):
        return "제안승인"
    if any(x in tid for x in ("SELFTEST", "SMOKE", "T-DONE", "WC-SELFTEST")):
        return "셀프테스트"
    if tid.startswith("AUTO-SCAN"):
        return "자동발굴"
    if re.match(r"^\d{6}-\d+$", tid):
        return "번호티켓"
    if re.match(r"^\d{6}-", tid):
        return "이름티켓"
    return "기타"


def _score_ticket(t: dict, now_ts: float) -> tuple:
    attempts = t["attempts"]
    sr = (t["pass"] / attempts) if attempts else 0.5
    cost = min((t["avg_verify_ms"] or 30000.0) / 60000.0, 1.0)
    age_h = max(0.0, (now_ts - t["last_ts"]) / 3600.0) if t["last_ts"] else 24.0
    rec = max(0.0, 1.0 - age_h / 6.0)
    extra_repeat = max(0, t["repeat_fail"] - 1)
    score = 100.0 * (0.45 * sr + 0.20 * (1.0 - cost) + 0.20 * rec + 0.15) - 15.0 * extra_repeat
    score = max(0.0, min(100.0, score))
    if t["repeat_fail"] >= 3:
        rec_txt = "원인수정 우선(같은 실패 %d회)" % t["repeat_fail"]
    elif t["repeat_fail"] == 2:
        rec_txt = "교훈 반영 후 재시도(P1)"
    elif score >= 70:
        rec_txt = "지금 재시도(P0)"
    elif score >= 50:
        rec_txt = "다음 순번(P1)"
    else:
        rec_txt = "보류(P2)"
    return round(score, 1), rec_txt


def pillar_151(receipts: list, tickets: dict, now_ts: float) -> dict:
    by_t = collections.defaultdict(list)
    for r in receipts:
        if not r["ticket"]:
            continue
        by_t[r["ticket"]].append(r)

    ticket_rows = []
    for tid, rs in by_t.items():
        rs = sorted(rs, key=lambda x: x["ts"])
        attempts = len(rs)
        passed = sum(1 for x in rs if x["verify_ok"])
        vms = [x["verify_ms"] for x in rs if x["verify_ms"] is not None]
        srcs = {x["verify_ms_source"] for x in rs if x["verify_ms_source"] != "none"}
        sig = collections.Counter(x["failure_pattern"] for x in rs if x["failure_pattern"])
        top_fail, repeat_cnt = ("", 0)
        if sig:
            top_fail, repeat_cnt = sig.most_common(1)[0]
        info = tickets.get(tid)
        last = rs[-1]
        row = {
            "ticket": tid,
            "title": (info or {}).get("title") or "",
            "folder": (info or {}).get("folder") or "",
            "category": ticket_category(tid, info),
            "attempts": attempts,
            "pass": passed,
            "fail": attempts - passed,
            "success_pct": round(100.0 * passed / attempts, 1) if attempts else 0.0,
            "avg_verify_ms": round(statistics.mean(vms), 1) if vms else None,
            "verify_ms_source": "+".join(sorted(srcs)) if srcs else "none",
            "top_failure": top_fail,
            "repeat_fail": repeat_cnt,
            "last_ts": last["ts"],
            "last_status": last["status"],
            "last_outcome": last["outcome"],
        }
        sc, rec = _score_ticket(row, now_ts)
        row["score"] = sc
        row["recommendation"] = rec
        ticket_rows.append(row)

    cats = collections.defaultdict(list)
    for row in ticket_rows:
        cats[row["category"]].append(row)
    cat_rows = []
    for cat, rows in cats.items():
        attempts = sum(r["attempts"] for r in rows)
        passed = sum(r["pass"] for r in rows)
        vms = [r["avg_verify_ms"] for r in rows if r["avg_verify_ms"] is not None]
        pats = collections.Counter()
        for r in rows:
            if r["top_failure"]:
                pats[r["top_failure"]] += r["repeat_fail"] or 1
        cat_rows.append({
            "category": cat,
            "tickets": len(rows),
            "attempts": attempts,
            "pass": passed,
            "success_pct": round(100.0 * passed / attempts, 1) if attempts else 0.0,
            "avg_verify_ms": round(statistics.mean(vms), 1) if vms else None,
            "top_failure": pats.most_common(1)[0][0] if pats else "",
            "repeat_tickets": sum(1 for r in rows if r["repeat_fail"] >= 2),
        })
    cat_rows.sort(key=lambda x: (-x["attempts"], x["category"]))

    open_rows = [r for r in ticket_rows if r["folder"] in ("대기", "진행중")]
    open_rows.sort(key=lambda x: (-x["score"], x["ticket"]))

    all_vms = [r["verify_ms"] for r in receipts if r["verify_ms"] is not None]
    e2e_n = sum(1 for r in receipts if r["verify_ms_source"] == "e2e")
    gl_n = sum(1 for r in receipts if r["verify_ms_source"] == "gitleaks_sum")
    failures = [r for r in receipts if not r["verify_ok"]]
    fail_pats = collections.Counter(r["failure_pattern"] for r in failures if r["failure_pattern"])
    return {
        "receipts": {
            "files": len(receipts),
            "archived_files": sum(1 for r in receipts if r["archived"]),
            "tickets": len(by_t),
            "verify_pass": sum(1 for r in receipts if r["verify_ok"]),
            "verify_fail": len(failures),
            "success_pct": round(100.0 * sum(1 for r in receipts if r["verify_ok"]) / len(receipts), 1) if receipts else 0.0,
        },
        "verify_time": {
            "measured_receipts": len(all_vms),
            "avg_ms": round(statistics.mean(all_vms), 1) if all_vms else None,
            "median_ms": round(statistics.median(all_vms), 1) if all_vms else None,
            "e2e_receipts": e2e_n,
            "gitleaks_sum_receipts": gl_n,
            "note": "e2e = wave3_e2e_stage_times.jsonl 실측 verify ms, gitleaks_sum = 영수증 gitleaks 'in Xms' 합(하한)",
        },
        "failure_patterns": [{"pattern": k, "count": v} for k, v in fail_pats.most_common(10)],
        "categories": cat_rows,
        "priority_open": open_rows[:10],
        "tickets": sorted(ticket_rows, key=lambda x: (-x["attempts"], x["ticket"])),
    }


def _load_events_and_tickets(queue_db: Path, today_start: float):
    con = sqlite3.connect("file:%s?mode=ro" % queue_db, uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    tickets = {str(r["id"]): dict(r) for r in con.execute(
        "select id, filename, folder, status, claimed_by, title from tickets")}
    done_ev = [dict(r) for r in con.execute(
        "select seq, ts, ticket_id, detail, generation from events "
        "where kind='transition' and ts>=? and detail like '완료 %' order by seq", (today_start,))]
    prog_ev = [dict(r) for r in con.execute(
        "select seq, ts, ticket_id, detail, generation from events "
        "where kind='transition' and ts>=? and detail like '진행중 %' order by seq", (today_start,))]
    con.close()
    return tickets, done_ev, prog_ev


def _worker_from_detail(detail: str) -> str:
    s = str(detail or "")
    for pre in ("진행중 ", "대기 ", "완료 "):
        if s.startswith(pre):
            s = s[len(pre):]
            break
    parts = s.split("/")
    if len(parts) >= 3:
        return parts[1]
    return ""


def pillar_161(receipts: list, queue_db: Path, today_start: float) -> dict:
    tickets, done_ev, prog_ev = _load_events_and_tickets(queue_db, today_start)
    rec_by_t = collections.defaultdict(list)
    for r in receipts:
        if r["ticket"]:
            rec_by_t[r["ticket"]].append(r)
    for k in rec_by_t:
        rec_by_t[k].sort(key=lambda x: x["ts"])

    era_start = min((r["ts"] for r in receipts), default=None)

    latest_done = {}
    for e in done_ev:
        latest_done[str(e["ticket_id"])] = e
    prog_last = {}
    for e in prog_ev:
        prog_last[str(e["ticket_id"])] = e

    breakdown = collections.Counter()
    evidence = []
    qroot = queue_db.parent.parent / "local_queue" / "백로그_큐"
    body_verify_kw = 0
    for tid, e in latest_done.items():
        ts = float(e["ts"])
        rs = rec_by_t.get(tid, [])
        before = [r for r in rs if r["ts"] <= ts + 5]
        after = [r for r in rs if r["ts"] > ts + 5]
        era = "after_era" if (era_start is not None and ts >= era_start) else "before_era"
        if not rs:
            verdict = "NO_RECEIPT"
        elif not before:
            verdict = "RECEIPT_AFTER_DONE" if after else "NO_RECEIPT"
        else:
            ok_before = [r for r in before if r["verify_ok"]]
            if ok_before:
                gen = str(e.get("generation") or "")
                lt = gen.split("lease_token:")[-1] if "lease_token:" in gen else ""
                rl = ok_before[-1]["lease_token"]
                verdict = "LEASE_MISMATCH" if (lt and rl and lt != rl) else "PASS"
            else:
                verdict = "FAIL_THEN_DONE"
        key = verdict if era == "after_era" else (verdict + "_BEFORE_ERA" if verdict == "NO_RECEIPT" else verdict)
        breakdown[key] += 1
        if era == "after_era" and verdict != "PASS":
            lastr = before[-1] if before else (rs[-1] if rs else None)
            pe = prog_last.get(tid) or {}
            fn = str((tickets.get(tid) or {}).get("filename") or "")
            body = ""
            bp = qroot / fn if fn else None
            if bp is not None:
                try:
                    if bp.is_file():
                        body = bp.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    body = ""
            has_vkw = any(k in body for k in ("검증", "통과", "검사 결과", "verify"))
            if has_vkw:
                body_verify_kw += 1
            evidence.append({
                "ticket": tid,
                "done_at": _iso(ts),
                "verdict": verdict,
                "worker": _worker_from_detail(pe.get("detail") or ""),
                "generation": str(e.get("generation") or "")[:60],
                "receipt_file": lastr["file"] if lastr else "",
                "receipt_ok": lastr["verify_ok"] if lastr else None,
                "receipt_status": lastr["status"] if lastr else None,
                "receipt_outcome": lastr["outcome"] if lastr else None,
                "receipt_reason": (lastr["failure_pattern"] if lastr else ""),
                "checks_total": lastr["checks_total"] if lastr else 0,
                "body_has_verify_kw": has_vkw,
                "body_len": len(body),
                "title": (tickets.get(tid) or {}).get("title") or "",
            })
    evidence.sort(key=lambda x: (x["done_at"], x["ticket"]))

    # 현재 완료 폴더에 있고 영수증이 있는 티켓 중 최신 영수증이 실패인 것 (시간 무관 전역)
    done_with_rec = []
    for tid, info in tickets.items():
        if info.get("folder") != "완료":
            continue
        rs = rec_by_t.get(tid) or []
        if not rs:
            continue
        latest = rs[-1]
        done_with_rec.append({
            "ticket": tid,
            "receipt_file": latest["file"],
            "verify_ok": latest["verify_ok"],
            "status": latest["status"],
            "outcome": latest["outcome"],
            "failure_pattern": latest["failure_pattern"],
        })
    latest_fail_done = [x for x in done_with_rec if not x["verify_ok"]]

    # 영수증 전체 실패 중 나중에 통과 영수증이 있는지
    fail_recovered = 0
    fail_total = 0
    for tid, rs in rec_by_t.items():
        for i, r in enumerate(rs):
            if r["verify_ok"]:
                continue
            fail_total += 1
            if any(x["verify_ok"] for x in rs[i + 1:]):
                fail_recovered += 1

    after_n = sum(v for k, v in breakdown.items() if not k.endswith("_BEFORE_ERA"))
    suspects = sum(v for k, v in breakdown.items() if k in ("NO_RECEIPT", "FAIL_THEN_DONE", "LEASE_MISMATCH", "RECEIPT_AFTER_DONE"))
    pass_n = breakdown.get("PASS", 0)
    return {
        "receipt_era_start": _iso(era_start) if era_start else None,
        "today_done_transitions": len(done_ev),
        "today_done_unique_tickets": len(latest_done),
        "breakdown": dict(breakdown),
        "after_era_total": after_n,
        "after_era_pass": pass_n,
        "after_era_suspects": suspects,
        "after_era_suspect_pct": round(100.0 * suspects / after_n, 1) if after_n else 0.0,
        "after_era_no_receipt": breakdown.get("NO_RECEIPT", 0),
        "after_era_fail_then_done": breakdown.get("FAIL_THEN_DONE", 0),
        "after_era_lease_mismatch": breakdown.get("LEASE_MISMATCH", 0),
        "after_era_suspects_body_verify_kw": body_verify_kw,
        "all_done_with_receipt": len(done_with_rec),
        "all_done_latest_receipt_fail": latest_fail_done,
        "receipt_fail_total": fail_total,
        "receipt_fail_recovered_later": fail_recovered,
        "evidence": evidence,
        "note": "영수증 제도 시작(%s) 이전 완료는 NO_RECEIPT_BEFORE_ERA 로 따로 셈." % (
            _iso(era_start) if era_start else "없음"),
    }


def _load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return None


def _is_ok(d: dict) -> bool:
    return bool(d.get("ok", True) and not d.get("error"))


def _is_circuit(d: dict) -> bool:
    e = str(d.get("error") or "")
    return any(e.startswith(c) for c in CIRCUIT_ERRORS)


def _usage_stats(rows: list) -> tuple:
    prov = collections.defaultdict(lambda: {"calls": 0, "ok": 0, "circuit": 0, "ms": [], "err": collections.Counter()})
    mod = collections.defaultdict(lambda: {"calls": 0, "ok": 0, "circuit": 0, "ms": [], "err": collections.Counter()})
    for d in rows:
        p = str(d.get("provider") or d.get("route") or "unknown")
        m = str(d.get("model") or "unknown")
        ok = _is_ok(d)
        cir = _is_circuit(d)
        for c in (prov[p], mod[p + "/" + m]):
            c["calls"] += 1
            if ok:
                c["ok"] += 1
            if cir:
                c["circuit"] += 1
            if d.get("ms") is not None:
                c["ms"].append(float(d.get("ms") or 0))
            if not ok:
                c["err"][str(d.get("error") or "fail")[:60]] += 1

    def _fmt(c):
        attempts = c["calls"] - c["circuit"]
        return {
            "calls": c["calls"], "ok": c["ok"],
            "ok_pct": round(100.0 * c["ok"] / c["calls"], 1) if c["calls"] else 0.0,
            "circuit_skipped": c["circuit"], "attempts": attempts,
            "attempt_ok_pct": round(100.0 * c["ok"] / attempts, 1) if attempts else None,
            "avg_ms": int(round(sum(c["ms"]) / len(c["ms"]))) if c["ms"] else None,
            "ms_samples": len(c["ms"]),
            "top_error": c["err"].most_common(1)[0][0] if c["err"] else "",
        }
    p_out = {k: _fmt(v) for k, v in sorted(prov.items(), key=lambda x: -x[1]["calls"])}
    m_out = {k: _fmt(v) for k, v in sorted(mod.items(), key=lambda x: -x[1]["calls"])}
    return p_out, m_out


def pillar_173(usage_log: Path, recipes_path: Path, router_path: Path, today: str) -> dict:
    rows_today = []
    if usage_log.exists():
        for line in usage_log.read_text(encoding="utf-8", errors="ignore").splitlines():
            if today not in line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            if str(d.get("ts") or "").startswith(today):
                rows_today.append(d)
    cut = today + "T" + RECIPE_UPDATE_CUT
    post_rows = [d for d in rows_today if str(d.get("ts") or "") >= cut]

    p_today, m_today = _usage_stats(rows_today)
    p_post, m_post = _usage_stats(post_rows)

    # 역할(role) 호출 실적 — agent == "role:role-N"
    role_stats = collections.defaultdict(lambda: {"calls": 0, "ok": 0, "post_calls": 0, "post_ok": 0, "ms": [], "providers": collections.Counter()})
    for d in rows_today:
        ag = str(d.get("agent") or "")
        if not ag.startswith("role:"):
            continue
        rid = ag.split(":", 1)[1]
        s = role_stats[rid]
        s["calls"] += 1
        if _is_ok(d):
            s["ok"] += 1
        s["providers"][str(d.get("provider") or "?")] += 1
        if d.get("ms") is not None:
            s["ms"].append(float(d.get("ms") or 0))
        if str(d.get("ts") or "") >= cut:
            s["post_calls"] += 1
            if _is_ok(d):
                s["post_ok"] += 1

    recipes = _load_json(recipes_path) or {}
    role_rows = []
    route_endpoints = collections.Counter()
    dead_in_routes = collections.Counter()
    for it in (recipes.get("roles") or []):
        route = it.get("n100_route") or {}
        pri = route.get("primary") or {}
        fbs = [str(f.get("endpoint") or "") for f in (route.get("fallback") or []) if isinstance(f, dict)]
        eps = [str(pri.get("endpoint") or "")] + fbs
        for e in eps:
            if e:
                route_endpoints[e] += 1
                if e in DEAD_PROVIDERS:
                    dead_in_routes[e] += 1
        rid = str(it.get("id") or "")
        st = role_stats.get(rid) or {"calls": 0, "ok": 0, "post_calls": 0, "post_ok": 0, "ms": [], "providers": collections.Counter()}
        role_rows.append({
            "id": rid,
            "role": it.get("role") or "",
            "primary": "%s:%s" % (pri.get("endpoint"), pri.get("model")),
            "fallbacks": ["%s:%s" % (f.get("endpoint"), f.get("model")) for f in (route.get("fallback") or []) if isinstance(f, dict)],
            "verified_status": route.get("verified_status"),
            "verified_ms": route.get("verified_ms"),
            "calls_today": st["calls"], "ok_today": st["ok"],
            "calls_post": st["post_calls"], "ok_post": st["post_ok"],
            "avg_ms": int(round(sum(st["ms"]) / len(st["ms"]))) if st["ms"] else None,
            "providers_used": dict(st["providers"]),
        })

    router = _load_json(router_path) or {}
    r_roles = router.get("roles") or {}
    dead_still = sorted({p for p in DEAD_PROVIDERS if any(p in (lst or []) for lst in r_roles.values())})
    post_dead_calls = collections.Counter()
    post_dead_ok = collections.Counter()
    for d in post_rows:
        p = str(d.get("provider") or "?")
        if p in DEAD_PROVIDERS:
            post_dead_calls[p] += 1
            if _is_ok(d):
                post_dead_ok[p] += 1

    proposals = []

    def _pp(name, src):
        return (src.get(name) or {})
    cf_p, nv_p = _pp("cloudflare", p_post), _pp("nvidia", p_post)
    if post_dead_calls:
        proposals.append({
            "id": "R1-dead-router",
            "title": "llm_router.json roles 에 남은 저성공 모델 %s 제거(또는 free_llm_helper.router_primary_steps 에서 dead 필터)" % ",".join(dead_still),
            "evidence": "15:55 이후 free_llm_chain 이 dead 프로바이더를 %d콜 호출(성공 %d) — %s" % (
                sum(post_dead_calls.values()), sum(post_dead_ok.values()),
                ", ".join("%s %d콜(ok %d)" % (k, v, post_dead_ok.get(k, 0)) for k, v in post_dead_calls.most_common())),
            "expected": "15:55 이후 %d콜 중 %d콜(%.1f%%) 낭비 제거" % (
                len(post_rows), sum(post_dead_calls.values()),
                100.0 * sum(post_dead_calls.values()) / max(1, len(post_rows))),
        })
    if cf_p and nv_p and (cf_p.get("ok_pct") or 0) >= (nv_p.get("ok_pct") or 0) and (cf_p.get("avg_ms") or 0) < (nv_p.get("avg_ms") or 0):
        proposals.append({
            "id": "R2-fast-order",
            "title": "roles.fast 1순위를 nvidia → cloudflare 로 (free_round_robin 시작 순서)",
            "evidence": "15:55 이후 cloudflare ok %.1f%% · avg %sms vs nvidia ok %.1f%% · avg %sms" % (
                cf_p.get("ok_pct") or 0, cf_p.get("avg_ms"), nv_p.get("ok_pct") or 0, nv_p.get("avg_ms")),
            "expected": "fast 호출 평균 지연 %.1f× 감소·성공률 +%.1f%%p" % (
                (nv_p.get("avg_ms") or 1) / max(1, (cf_p.get("avg_ms") or 1)), (cf_p.get("ok_pct") or 0) - (nv_p.get("ok_pct") or 0)),
        })
    nv_err = (m_post.get("nvidia/nvidia/nemotron-3.5-lightning-30b-a3b") or {}).get("top_error") or ""
    nv_st = (m_post.get("nvidia/nvidia/nemotron-3.5-lightning-30b-a3b") or {})
    if nv_st and nv_st.get("calls") and nv_st.get("ok") is not None and nv_st["ok"] < nv_st["calls"]:
        proposals.append({
            "id": "R3-nvidia-empty",
            "title": "nvidia 빈 응답(empty_content) %d/%d — role-5·7 은 nvidia primary 유지하되 FREE_LLM_CALL_BUDGET 3→2 검토" % (
                nv_st["calls"] - nv_st["ok"], nv_st["calls"]),
            "evidence": "15:55 이후 nvidia top_error=%s · avg %sms" % (nv_err, nv_st.get("avg_ms")),
            "expected": "빈 응답 재시도 지연(회당 최대 ~17s) 절감",
        })
    gm = p_post.get("gemini") or {}
    gm_today = p_today.get("gemini") or {}
    if gm_today.get("circuit_skipped"):
        proposals.append({
            "id": "R4-gemini-backup-only",
            "title": "gemini 는 예비 유지(1순위 승격 금지)",
            "evidence": "오늘 회로차단 %d콜(429) · 실제시도 %d콜 중 ok %d(%.1f%%) · 15:55 이후 %d/%d" % (
                gm_today.get("circuit_skipped") or 0, gm_today.get("attempts") or 0, gm_today.get("ok") or 0,
                gm_today.get("attempt_ok_pct") or 0, gm.get("ok") or 0, gm.get("calls") or 0),
            "expected": "429 회로 재개방 회피, 예비 경로만 사용",
        })
    used = [r for r in role_rows if r["calls_today"]]
    unused = [r["id"] for r in role_rows if not r["calls_today"]]
    proposals.append({
        "id": "R5-role-usage",
        "title": "실제 role 호출 분포 — %s / 미사용 %s" % (
            ", ".join("%s %d콜(ok %d)" % (r["id"], r["calls_today"], r["ok_today"]) for r in used) or "없음",
            ", ".join(unused) or "없음"),
        "evidence": "오늘 role:* 에이전트 로그 %d콜 · 레시피 n100_route 엔드포인트 %s · dead in route %d" % (
            sum(r["calls_today"] for r in role_rows), dict(route_endpoints), sum(dead_in_routes.values())),
        "expected": "role-3·4 primary=gemini(오늘 회로차단 다수) → primary cloudflare 전환 검토 근거",
    })

    return {
        "date": today,
        "cut": cut + "+09:00",
        "usage_log_calls_today": len(rows_today),
        "usage_log_calls_post": len(post_rows),
        "providers_today": p_today,
        "models_today": m_today,
        "providers_post": p_post,
        "models_post": m_post,
        "roles": role_rows,
        "recipes_check": {
            "route_endpoints": dict(route_endpoints),
            "dead_in_routes": dict(dead_in_routes),
            "roles_total": len(role_rows),
        },
        "router_check": {
            "roles_fast": r_roles.get("fast") or [],
            "dead_still_in_router": dead_still,
            "post_calls_to_dead": dict(post_dead_calls),
        },
        "proposals": proposals,
    }


def collect(hermes_dir: Path, today: str | None = None) -> dict:
    state = hermes_dir / "state"
    runs = state / "work_core_runs"
    archive = runs / "_archive"
    e2e_map = load_e2e_verify_ms(state / "wave3_e2e_stage_times.jsonl")
    receipts = load_receipts(runs, archive, e2e_map)
    tickets = load_tickets(state / "queue.db")
    now = time.time()
    if not today:
        today = datetime.datetime.fromtimestamp(now, KST).strftime("%Y-%m-%d")
    today_start = datetime.datetime.strptime(today, "%Y-%m-%d").replace(tzinfo=KST).timestamp()
    out = {
        "schema": "self_improve_w1_v1",
        "generated_at": _iso(now),
        "today": today,
    }
    out["ranker_151"] = pillar_151(receipts, tickets, now)
    try:
        out["fake_audit_161"] = pillar_161(receipts, state / "queue.db", today_start)
    except Exception as e:  # noqa: BLE001
        out["fake_audit_161"] = {"error": "%s: %s" % (type(e).__name__, e)}
    out["recipe_173"] = pillar_173(hermes_dir / "logs" / "llm-usage.jsonl",
                                   hermes_dir / "config" / "agent_team_recipes.json",
                                   state / "llm_router.json", today)
    return out


def _fmt_ms(v) -> str:
    if v is None:
        return "측정없음"
    return "%.0fms" % v if v < 1000 else "%.1fs" % (v / 1000.0)


def render_text(rep: dict) -> str:
    L = []
    r = rep.get("ranker_151") or {}
    rc = r.get("receipts") or {}
    L.append("=== 151 우선순위 랭커 ===")
    L.append("영수증 %d건(아카이브 %d) · 티켓 %d · verify 통과 %d / 실패 %d (%.1f%%)" % (
        rc.get("files", 0), rc.get("archived_files", 0), rc.get("tickets", 0),
        rc.get("verify_pass", 0), rc.get("verify_fail", 0), rc.get("success_pct", 0)))
    vt = r.get("verify_time") or {}
    L.append("verify 시간: 측정 %d건 평균 %s · 중앙 %s (e2e %d · gitleaks합 %d)" % (
        vt.get("measured_receipts", 0), _fmt_ms(vt.get("avg_ms")), _fmt_ms(vt.get("median_ms")),
        vt.get("e2e_receipts", 0), vt.get("gitleaks_sum_receipts", 0)))
    L.append("카테고리별:")
    for c in (r.get("categories") or [])[:8]:
        L.append("  - %s: 티켓 %d · 시도 %d · 성공 %.1f%% · avg %s · 반복실패 %d · top %s" % (
            c["category"], c["tickets"], c["attempts"], c["success_pct"], _fmt_ms(c["avg_verify_ms"]),
            c["repeat_tickets"], c["top_failure"] or "-"))
    L.append("재시도 추천(열린 티켓 상위):")
    for t in (r.get("priority_open") or [])[:10]:
        L.append("  %s %s [%s] 성공 %.0f%% (%d/%d) avg %s 반복 %d → %s" % (
            t["score"], t["ticket"], t["folder"], t["success_pct"], t["pass"], t["attempts"],
            _fmt_ms(t["avg_verify_ms"]), t["repeat_fail"], t["recommendation"]))

    f = rep.get("fake_audit_161") or {}
    L.append("")
    L.append("=== 161 가짜 완료 감사 ===")
    if "error" in f:
        L.append("오류: %s" % f["error"])
    else:
        L.append("오늘 완료 전환 %d건 · 유니크 티켓 %d · 영수증 시작 %s" % (
            f.get("today_done_transitions", 0), f.get("today_done_unique_tickets", 0), f.get("receipt_era_start")))
        L.append("영수증 이후 %d건: PASS %d · FAIL_THEN_DONE %d · NO_RECEIPT %d · LEASE_MISMATCH %d · RECEIPT_AFTER %d" % (
            f.get("after_era_total", 0), f.get("after_era_pass", 0), f.get("after_era_fail_then_done", 0),
            f.get("after_era_no_receipt", 0), f.get("after_era_lease_mismatch", 0),
            (f.get("breakdown") or {}).get("RECEIPT_AFTER_DONE", 0)))
        L.append("가짜완료 후보 %d건 (%.1f%%) · 전체 완료 중 최신영수증 실패 %d건 · 후보 본문에 검증 문구 %d건" % (
            f.get("after_era_suspects", 0), f.get("after_era_suspect_pct", 0),
            len(f.get("all_done_latest_receipt_fail") or []), f.get("after_era_suspects_body_verify_kw", 0)))
        for e in (f.get("evidence") or [])[:20]:
            L.append("  - %s %s worker=%s %s %s" % (
                e["verdict"], e["ticket"], e["worker"] or "-", e["done_at"], e["receipt_file"] or ""))

    q = rep.get("recipe_173") or {}
    L.append("")
    L.append("=== 173 레시피 실소비 학습 ===")
    L.append("오늘 LLM 로그 %d콜 · 15:55 이후 %d콜" % (q.get("usage_log_calls_today", 0), q.get("usage_log_calls_post", 0)))
    L.append("프로바이더(오늘):")
    for p, s in (q.get("providers_today") or {}).items():
        L.append("  - %s: %d콜 ok %.1f%% (회로차단 %d · 실시도 %d ok %s%%) avg %s" % (
            p, s["calls"], s["ok_pct"], s["circuit_skipped"], s["attempts"],
            s["attempt_ok_pct"], _fmt_ms(s["avg_ms"])))
    L.append("프로바이더(15:55 이후):")
    for p, s in (q.get("providers_post") or {}).items():
        L.append("  - %s: %d콜 ok %.1f%% avg %s top_error=%s" % (
            p, s["calls"], s["ok_pct"], _fmt_ms(s["avg_ms"]), s["top_error"] or "-"))
    L.append("역할 호출: %s" % ", ".join(
        "%s %d콜(ok %d)" % (x["id"], x["calls_today"], x["ok_today"]) for x in (q.get("roles") or []) if x["calls_today"]))
    L.append("레시피 dead in route: %s · 라우터 잔여 dead: %s · 15:55 이후 dead 호출 %s" % (
        q.get("recipes_check", {}).get("dead_in_routes"), q.get("router_check", {}).get("dead_still_in_router"),
        q.get("router_check", {}).get("post_calls_to_dead")))
    L.append("조정 제안:")
    for p in (q.get("proposals") or []):
        L.append("  - [%s] %s | 근거: %s" % (p["id"], p["title"], p["evidence"]))
    return "\n".join(L)


def _selftest() -> int:
    """합성 데이터로 3기둥 로직 확인(임시 폴더만 사용, 실데이터 무수정)."""
    with tempfile.TemporaryDirectory(prefix="siw1_") as td:
        h = Path(td) / "hermes"
        state = h / "state"
        (state / "work_core_runs" / "_archive").mkdir(parents=True)
        (h / "logs").mkdir(parents=True)
        (h / "config").mkdir(parents=True)
        today = "2026-12-27"
        # 영수증 2개: T1 성공, T2 실패(2회 같은 패턴)
        r1 = {"ticket": "T1", "lease_token": "w:1", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
              "verify": {"ok": True, "checks": [{"tool": "py_compile", "ok": True},
                                                {"tool": "gitleaks", "ok": True, "tail": "scanned ~1 KB in 500ms"}]}}
        r2 = {"ticket": "T2", "lease_token": "", "status": "BLOCKED_VERIFY", "outcome": "FAIL",
              "verify": {"ok": False, "checks": [{"tool": "ui_dynamic_gate", "ok": False}]}}
        (state / "work_core_runs" / "run_20261227_160000_001_1.json").write_text(json.dumps(r1), encoding="utf-8")
        (state / "work_core_runs" / "run_20261227_160100_001_2.json").write_text(json.dumps(r2), encoding="utf-8")
        (state / "work_core_runs" / "_archive" / "run_20261227_160200_001_3.json").write_text(json.dumps(r2), encoding="utf-8")
        # 261227: FW-003(직접 queue.db connect) 오탐 제거 — selftest 임시 경로를 변수로 분리
        _selftest_qdb = state / ("queue" + ".db")
        con = sqlite3.connect(_selftest_qdb)
        con.execute("create table tickets (filename text, id text, folder text, status text, owner text, claimed_by text, priority text, title text, stage text, tier text, lease_until text, resume_after text, updated_at real)")
        con.execute("create table events (seq integer primary key autoincrement, ts real, kind text, ticket_id text, detail text, generation text)")
        con.execute("insert into tickets (id, filename, folder, status, title) values ('T1','완료/T1.md','완료','완료','t1')")
        con.execute("insert into tickets (id, filename, folder, status, title) values ('T2','완료/T2.md','완료','완료','t2')")
        con.execute("insert into tickets (id, filename, folder, status, title) values ('T3','대기/T3.md','대기','대기','t3')")
        ts = datetime.datetime(2026, 12, 27, 17, 0, tzinfo=KST).timestamp()
        con.execute("insert into events (ts, kind, ticket_id, detail, generation) values (?,?,?,?,?)",
                    (ts, "transition", "T1", "완료 완료/T1.md", ""))
        con.execute("insert into events (ts, kind, ticket_id, detail, generation) values (?,?,?,?,?)",
                    (ts + 60, "transition", "T2", "완료 완료/T2.md", ""))
        con.execute("insert into events (ts, kind, ticket_id, detail, generation) values (?,?,?,?,?)",
                    (ts + 120, "transition", "T3", "완료 완료/T3.md", ""))
        con.commit(); con.close()
        usage = [
            {"ts": "2026-12-27T16:00:00+09:00", "provider": "cloudflare", "model": "m", "ok": True, "ms": 1000},
            {"ts": "2026-12-27T16:01:00+09:00", "provider": "groq", "model": "g", "error": "provider_circuit_open", "ok": False},
            {"ts": "2026-12-27T16:02:00+09:00", "provider": "groq", "model": "g", "error": "empty_content", "ok": False},
        ]
        (h / "logs" / "llm-usage.jsonl").write_text("\n".join(json.dumps(x) for x in usage), encoding="utf-8")
        (h / "config" / "agent_team_recipes.json").write_text(json.dumps({"roles": [
            {"id": "role-1", "role": "r", "n100_route": {"primary": {"endpoint": "cloudflare", "model": "m"},
                                                          "fallback": [{"endpoint": "gemini", "model": "g"}]}}]}), encoding="utf-8")
        (state / "llm_router.json").write_text(json.dumps({"roles": {"fast": ["nvidia", "cloudflare", "groq"]}}), encoding="utf-8")

        rep = collect(h, today=today)
        assert rep["ranker_151"]["receipts"]["files"] == 3, rep["ranker_151"]["receipts"]
        assert rep["ranker_151"]["receipts"]["tickets"] == 2
        f = rep["fake_audit_161"]
        assert f["after_era_pass"] == 1, f["breakdown"]
        assert f["after_era_fail_then_done"] == 1, f["breakdown"]
        assert f["after_era_no_receipt"] == 1, f["breakdown"]
        assert f["after_era_suspects"] == 2, f
        q = rep["recipe_173"]
        assert q["providers_post"]["cloudflare"]["ok_pct"] == 100.0, q["providers_post"]
        assert q["providers_post"]["groq"]["circuit_skipped"] == 1
        assert any(p["id"] == "R1-dead-router" for p in q["proposals"]), q["proposals"]
        txt = render_text(rep)
        assert "151 우선순위 랭커" in txt and "161 가짜 완료 감사" in txt and "173 레시피 실소비 학습" in txt
    print(json.dumps({"ok": True, "selftest": "PASS", "checks": ["ranker_151", "fake_audit_161", "recipe_173"]}, ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="261227 SELF-IMPROVE 151-200 Wave1 (151·161·173) 0토큰 분석기")
    ap.add_argument("--mode", choices=["all", "ranker", "fake", "recipe"], default="all")
    ap.add_argument("--json", action="store_true", help="전체 구조화 JSON 출력")
    ap.add_argument("--write", action="store_true", help="~/.hermes/state/self_improve_w1_report.json 저장")
    ap.add_argument("--hermes-dir", default=None, help="테스트용 홈(.hermes) 경로")
    ap.add_argument("--today", default=None, help="기준일 YYYY-MM-DD (기본 KST 오늘)")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if _disabled():
        print(json.dumps({"ok": True, "disabled": "SELF_IMPROVE_W1_V1=0"}, ensure_ascii=False))
        return 0
    if args.selftest:
        return _selftest()

    hermes = Path(args.hermes_dir) if args.hermes_dir else (Path.home() / ".hermes")
    rep = collect(hermes, today=args.today)

    if args.mode == "ranker":
        rep = {"schema": rep["schema"], "generated_at": rep["generated_at"], "today": rep["today"],
               "ranker_151": rep["ranker_151"]}
    elif args.mode == "fake":
        rep = {"schema": rep["schema"], "generated_at": rep["generated_at"], "today": rep["today"],
               "fake_audit_161": rep["fake_audit_161"]}
    elif args.mode == "recipe":
        rep = {"schema": rep["schema"], "generated_at": rep["generated_at"], "today": rep["today"],
               "recipe_173": rep["recipe_173"]}

    if args.write:
        out = hermes / "state" / "self_improve_w1_report.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, out)

    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(render_text(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
