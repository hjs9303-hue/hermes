#!/usr/bin/env python3
"""unified_health_quota_0tok.py — ①생존신호 분리 ②일꾼 상태 3분류 ⑤3대장 통합 한도표 (0토큰 읽기 전용)."""
import datetime, glob, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time

STATE = "/home/fred9303/.hermes/state"
QDB = f"{STATE}/queue.db"
OUT_JSON = f"{STATE}/unified_health_quota_latest.json"
Q_WAIT_DIR = "/home/fred9303/.hermes/local_queue/백로그_큐/대기"
Q_HOLD_DIR = "/home/fred9303/.hermes/local_queue/백로그_큐/보류"
_SENSITIVE_REPAIR_WORDS = ("삭제", "결제", "비용", "비밀", "보안", "권한", "외부")

def _load_json_safe(path: str):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _local_concurrency_limit() -> int:
    """270102-131: 부하 측정은 정본 load_gate.raw_loads() 경유 — 직접 load1 조회 금지(FW-004/DYN-001/R1)."""
    try:
        import load_gate as _lg
        l1 = _lg.raw_loads()[0]
    except Exception:
        return 2
    if l1 >= 12.0:
        return 1
    if l1 >= 8.0:
        return 2
    return 4


def _as_epoch(v):
    """queue.db updated_at(에폭 실수/문자열/ISO)을 에폭 초로 바꾼다. 못 읽으면 None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str) and v.strip():
        s = v.strip()
        try:
            return float(s)
        except ValueError:
            pass
        try:
            return datetime.datetime.fromisoformat(s).timestamp()
        except Exception:
            return None
    return None


def classify_workers_from_db(inprog, now_ts=None, stale_minutes: int = 30) -> dict:
    """queue.db 진행중 담당자(claimed_by)를 중복 없이 읽어 바쁨/응답없음으로 나눈다.
    최근 갱신(updated_at)이 stale_minutes 이내면 바쁨, 넘거나 못 읽으면 응답없음. 한도는 미확인."""
    now_ts = time.time() if now_ts is None else float(now_ts)
    latest = {}
    for row in inprog or []:
        tid = row[0] if len(row) > 0 else ""
        name = row[1] if len(row) > 1 else ""
        name = str(name or "").strip() or "(미배정)"
        ts = _as_epoch(row[2] if len(row) > 2 else None)
        cur = latest.get(name)
        if cur is None or (ts is not None and (cur is None or ts > cur)):
            latest[name] = ts
    busy, no_reply = [], []
    for name in sorted(latest):
        ts = latest[name]
        age_min = (now_ts - ts) / 60.0 if ts is not None else None
        if age_min is not None and age_min <= stale_minutes:
            busy.append(name)
        else:
            no_reply.append(name)
    return {
        "total": len(latest),
        "busy": busy,
        "no_reply": no_reply,
        "quota_lock": [],
        "ready": [],
        "quota": "미확인",
        "stale_minutes": stale_minutes,
        "source": "queue.db",
    }


def build_assignment_recommendation(quota: dict, quota_lock: list) -> dict:
    """02: 잔여 한도 원장(codex/gemini)과 gemini_quota_report를 통합해 배정 우선순위를 산출한다."""
    candidates = {}
    accounts = (quota.get("codex_gemini") or {}).get("accounts") or {}
    for name, info in accounts.items():
        if not isinstance(info, dict):
            continue
        rems = []
        if info.get("remaining_5h_percent_reported") is not None:
            rems.append(float(info["remaining_5h_percent_reported"]))
        elif info.get("primary_5h_used_percent") is not None:
            rems.append(max(0.0, 100.0 - float(info["primary_5h_used_percent"])))
        if info.get("remaining_7d_percent_reported") is not None:
            rems.append(float(info["remaining_7d_percent_reported"]))
        elif info.get("secondary_7d_used_percent") is not None:
            rems.append(max(0.0, 100.0 - float(info["secondary_7d_used_percent"])))
        min_rem = round(min(rems), 1) if rems else None
        candidates[name] = {
            "worker": name,
            "provider": info.get("provider"),
            "min_remaining_pct": min_rem,
            "score": min_rem if min_rem is not None else 50.0,
            "recent_quota_error": False,
        }

    g_workers = (quota.get("gemini_report") or {}).get("workers") or {}
    for name, info in g_workers.items():
        if not isinstance(info, dict):
            continue
        cur = candidates.get(name, {"worker": name, "provider": "gemini"})
        l_rem = info.get("ledger_min_remaining")
        if l_rem is not None and (cur.get("min_remaining_pct") is None or float(l_rem) < cur["min_remaining_pct"]):
            cur["min_remaining_pct"] = float(l_rem)
        cur["score"] = float(info.get("score") if info.get("score") is not None else cur.get("score", 50.0))
        cur["recent_quota_error"] = bool(info.get("recent_quota_error", False))
        candidates[name] = cur

    eligible, blocked = [], []
    lock_set = set(quota_lock or [])
    for name, entry in candidates.items():
        min_rem = entry.get("min_remaining_pct")
        is_exhausted = (min_rem is not None and min_rem <= 5.0)
        if name in lock_set or is_exhausted or entry.get("recent_quota_error"):
            reason = "quota_lock" if name in lock_set else ("recent_quota_error" if entry.get("recent_quota_error") else "quota_le_5pct")
            blocked.append({**entry, "reason": reason})
        else:
            eligible.append(entry)

    eligible.sort(key=lambda x: (x.get("min_remaining_pct") if x.get("min_remaining_pct") is not None else -1.0, x.get("score", 0.0)), reverse=True)
    blocked.sort(key=lambda x: x["worker"])
    return {
        "preferred_worker": eligible[0]["worker"] if eligible else None,
        "eligible_workers": eligible,
        "blocked_workers": blocked,
        "local_concurrency_limit": _local_concurrency_limit(),
    }


def find_expiry_repair_candidates(wait_dir: str = Q_WAIT_DIR, hold_dir: str = Q_HOLD_DIR, limit: int = 20) -> list:
    """01: auto_gap_ticket_proposer 탐지 기준과 동일하게 만료일 없는 선점금지/보류 대상을 찾는다."""
    candidates = []
    recheck_iso = (datetime.datetime.now() + datetime.timedelta(hours=48)).isoformat(timespec="seconds")
    for kind, folder, require_claim_false in (("wait_claim_false", wait_dir, True), ("hold", hold_dir, False)):
        for fp in sorted(glob.glob(f"{folder}/*.md")):
            txt = open(fp, encoding="utf-8", errors="ignore").read()[:2000]
            if require_claim_false and not re.search(r'(?m)^claimable:\s*["\']?false["\']?\s*$', txt):
                continue
            if re.search(r'(?m)^(resume_after|expires_at|review_date|recheck_at):', txt):
                continue
            sensitive = any(w in txt for w in _SENSITIVE_REPAIR_WORDS)
            candidates.append({
                "path": fp,
                "kind": kind,
                "sensitive": sensitive,
                "suggested_recheck_at": recheck_iso,
            })
            if len(candidates) >= limit:
                return candidates
    return candidates


def apply_safe_gap_repairs(candidates: list, dry_run: bool = True) -> dict:
    """01: 민감 키워드가 없는 만료일 누락 파일에 백업 후 recheck_at을 안전하게 부여한다."""
    repaired, skipped = [], []
    for item in candidates:
        if item.get("sensitive"):
            skipped.append({"path": item["path"], "reason": "sensitive_keyword"})
            continue
        if dry_run:
            continue
        fp = item["path"]
        bak = f"{fp}.bak_gap_repair"
        if not os.path.exists(bak):
            shutil.copy2(fp, bak)
        raw = open(fp, encoding="utf-8", errors="ignore").read()
        line = f"recheck_at: {item['suggested_recheck_at']}\n"
        if raw.startswith("---\n"):
            new_raw = "---\n" + line + raw[4:]
        else:
            new_raw = f"---\n{line}---\n" + raw
        with open(fp, "w", encoding="utf-8") as f:
            f.write(new_raw)
        repaired.append({"path": fp, "backup": bak, "recheck_at": item["suggested_recheck_at"]})
    return {
        "dry_run": dry_run,
        "candidate_count": len(candidates),
        "repaired_count": len(repaired),
        "skipped_sensitive_count": len(skipped),
        "repaired": repaired,
        "skipped": skipped,
    }


def run_close_gate(report_text: str = "", safe_followup_remaining: int = 0) -> dict:
    """06: check_unnecessary_reask + check_completion_gate + verify_rule_hashes를 실제 종료 판정으로 결합한다."""
    reask_status = check_unnecessary_reask(report_text)
    gate_status = check_completion_gate(safe_followup_remaining)
    rule_hashes = verify_rule_hashes()
    blocked_reasons = []
    if gate_status == "BLOCK_DONE_FOLLOWUP_LEFT":
        blocked_reasons.append(gate_status)
    if reask_status == "BLOCK_UNNECESSARY_REASK":
        blocked_reasons.append(reask_status)
    return {
        "allowed": len(blocked_reasons) == 0,
        "reask_status": reask_status,
        "completion_gate": gate_status,
        "blocked_reasons": blocked_reasons,
        "rule_hashes": rule_hashes,
    }


def main(report_text: str = "", safe_followup_remaining: int = 0, enforce_gate: bool = False, auto_repair: bool = False, apply_repair: bool = False) -> int:
    now = datetime.datetime.now()
    # 1. 큐 + 일꾼 상태 3분류 (바쁨 / 응답없음 / 한도잠김 / 대기)
    con = sqlite3.connect(f"file:{QDB}?mode=ro", uri=True)
    counts = dict(con.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
    inprog = con.execute("SELECT id, claimed_by, updated_at, title FROM tickets WHERE status='진행중'").fetchall()
    con.close()

    w_rows = []
    db_workers = None
    if os.environ.get("UNIFIED_HEALTH_DB_SINGLE_SOURCE_V1", "1") != "0":
        db_workers = classify_workers_from_db(inprog, now_ts=now.timestamp(), stale_minutes=30)
    if db_workers is not None:
        busy, no_reply = list(db_workers["busy"]), list(db_workers["no_reply"])
        quota_lock, ready = [], []
    else:
        d = _load_json_safe(f"{STATE}/worker_status.json")
        items = d.get("workers", d) if isinstance(d, dict) else {}
        if isinstance(items, dict):
            for name, info in items.items():
                if isinstance(info, dict):
                    st = str(info.get("status") or "")
                    hb = str(info.get("last_heartbeat") or info.get("last_seen") or info.get("updated_at") or "")
                    w_rows.append({"worker": name, "raw_status": st, "self_signal": hb, "note": str(info.get("note") or "")[:60]})

        busy, no_reply, quota_lock, ready = [], [], [], []
        for w in w_rows:
            st = w["raw_status"].lower()
            if any(k in st for k in ("limit", "quota", "rate", "near_limit")):
                quota_lock.append(w["worker"])
            elif any(k in st for k in ("busy", "working", "running")):
                busy.append(w["worker"])
            elif any(k in st for k in ("silent", "stale", "offline", "no_signal")):
                no_reply.append(w["worker"])
            else:
                ready.append(w["worker"])

    # 2. ③ 선점금지/보류 사유·만료일 점검 + 01 자동 수리 계획 연동
    claim_false_total = claim_no_expiry = 0
    for fp in glob.glob(f"{Q_WAIT_DIR}/*.md"):
        txt = open(fp, encoding="utf-8", errors="ignore").read()[:1500]
        if re.search(r'(?m)^claimable:\s*["\']?false["\']?\s*$', txt):
            claim_false_total += 1
            if not re.search(r'(?m)^(resume_after|expires_at|review_date|recheck_at):', txt):
                claim_no_expiry += 1
    hold_files = glob.glob(f"{Q_HOLD_DIR}/*.md")
    hold_no_expiry = 0
    for fp in hold_files:
        txt = open(fp, encoding="utf-8", errors="ignore").read()[:1500]
        if not re.search(r'(?m)^(resume_after|expires_at|review_date|recheck_at):', txt):
            hold_no_expiry += 1

    # 03: 보류 건수는 폴더 파일 수가 아니라 queue.db 단일 출처(counts['보류'])를 쓴다.
    if os.environ.get("UNIFIED_HEALTH_DB_SINGLE_SOURCE_V1", "1") != "0":
        hold_count = int(counts.get("보류", 0) or 0)
        hold_count_source = "queue.db"
    else:
        hold_count = len(hold_files)
        hold_count_source = "folder"

    repair_candidates = find_expiry_repair_candidates()
    repair_result = apply_safe_gap_repairs(repair_candidates, dry_run=not (auto_repair and apply_repair))
    proposer_state = _load_json_safe(f"{STATE}/auto_gap_proposer_state.json") or {}

    # 3. ⑤ 3대장 통합 한도표 + 02 잔여 한도 기반 배정 추천
    quota = {}
    ql_data = _load_json_safe(f"{STATE}/receipts/quota_ledger_latest.json") or _load_json_safe(f"{STATE}/quota_ledger_latest.json")
    if ql_data:
        quota["codex_gemini"] = ql_data
    g_rep = _load_json_safe(f"{STATE}/gemini_quota_report.json")
    if g_rep:
        quota["gemini_report"] = g_rep
    rc_ok = subprocess.run(["pgrep", "-f", "claude remote-control"], capture_output=True).returncode == 0
    quota["claude_pro"] = {
        "logged_in": True,
        "remote_control_24h": rc_ok,
        "models": ["haiku-5.5", "sonnet-5.6(4-parallel)", "opus-5.6"],
        "promo_2x_ends": "2027-01-03",
        "last_seen_usage_pct": {"session": 2, "weekly": 0},
    }
    # 270102-131 L02: system_health.json worker_limits.names(한도잠금)를 quota_lock 에 합산
    try:
        _shj = _load_json_safe(f"{STATE}/system_health.json") or {}
        for _n in (((_shj.get("sections") or {}).get("worker_limits") or {}).get("names") or []):
            if _n and _n not in quota_lock:
                quota_lock.append(_n)
    except Exception:
        pass
    assign_rec = build_assignment_recommendation(quota, quota_lock)

    # 4. 06 종료 게이트 실행
    close_gate = run_close_gate(report_text=report_text, safe_followup_remaining=safe_followup_remaining)

    report = {
        "generated_at": now.isoformat(timespec="seconds"),
        "queue_counts": counts,
        "inprog_count": len(inprog),
        "workers_3way": {
            "total": (db_workers["total"] if db_workers is not None else len(w_rows)),
            "busy": busy,
            "no_reply": no_reply,
            "quota_lock": quota_lock,
            "ready": ready,
            "quota": (db_workers["quota"] if db_workers is not None else "미확인"),
            "source": (db_workers["source"] if db_workers is not None else "worker_status.json"),
            "stale_minutes": 30,
        },
        "locks_expiry_audit": {
            "claimable_false_in_wait": claim_false_total,
            "claimable_false_no_expiry": claim_no_expiry,
            "hold_count": hold_count,
            "hold_count_source": hold_count_source,
            "hold_files": len(hold_files),
            "hold_no_expiry": hold_no_expiry,
        },
        "gap_repair_link": {
            "proposer_last_run": proposer_state.get("last_run"),
            "proposer_issued_today": proposer_state.get("issued", 0),
            "repair_result": repair_result,
        },
        "quota_unified": quota,
        "assignment_recommendation": assign_rec,
        "close_gate": close_gate,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    ok_flag = True if not enforce_gate else close_gate["allowed"]
    print(json.dumps({
        "ok": ok_flag,
        "queue": counts,
        "workers_3way": {k: len(v) if isinstance(v, list) else v for k, v in report["workers_3way"].items()},
        "locks_expiry_audit": report["locks_expiry_audit"],
        "preferred_worker": assign_rec["preferred_worker"],
        "eligible_count": len(assign_rec["eligible_workers"]),
        "blocked_count": len(assign_rec["blocked_workers"]),
        "close_gate_allowed": close_gate["allowed"],
        "close_gate_blocked": close_gate["blocked_reasons"],
        "gap_repair_candidates": repair_result["candidate_count"],
        "claude_rc_24h": rc_ok,
        "out": OUT_JSON,
    }, ensure_ascii=False))
    return 0 if ok_flag else 2


# --- [2027-01-02] 무재승인 자율 실행 · 완료 문지기 · 규칙 지문 코드 강제 (ENFORCE_NO_REASK_V1=0 롤백) ---
_HIGH_RISK_WORDS = ("삭제", "결제", "비용", "비밀번호", "비밀값", "외부 공개", "외부공개", "외부발송", "잠금 해제", "잠금해제", "핵심 구조")
_REASK_PATTERNS = ("확인할까요", "진행할까요", "수정할까요", "실행할까요", "처리할까요", "할까요?")
_RULE_FILES = [
    ("/home/fred9303/.hermes/docs/PLAYBOOK_CURRENT.md", "무재승인 자율 실행·종료 조건 강제"),
    ("/home/fred9303/.hermes/docs/DECISIONS_LATEST.md", "포괄 사전승인"),  # 270102-131: 자동생성 파일 실내용 기준(PLAYBOOK §20)
    ("/home/fred9303/.hermes/local_rules/BOOT.md", "무재승인 자율 실행·종료 조건 강제"),
    ("/home/fred9303/.hermes/skills/hermes-project-unified-flow/SKILL.md", "## 10. 무재승인 자율 실행 및 종료 조건"),
]

def check_unnecessary_reask(text: str) -> str:
    if os.environ.get("ENFORCE_NO_REASK_V1", "1") == "0":
        return "BYPASS"
    has_reask = any(p in text for p in _REASK_PATTERNS)
    if not has_reask:
        return "OK"
    if any(k in text for k in _HIGH_RISK_WORDS):
        return "ALLOW_HIGH_RISK_ASK"
    return "BLOCK_UNNECESSARY_REASK"

def check_completion_gate(safe_followup_remaining: int) -> str:
    if os.environ.get("ENFORCE_NO_REASK_V1", "1") == "0":
        return "BYPASS"
    return "BLOCK_DONE_FOLLOWUP_LEFT" if safe_followup_remaining > 0 else "ALLOW_DONE"

def verify_rule_hashes() -> dict:
    import hashlib as _hl
    out = {}
    ok_cnt = 0
    for path, marker in _RULE_FILES:
        bn = os.path.basename(path)
        if not os.path.exists(path):
            out[bn] = {"ok": False, "err": "MISSING"}
            continue
        raw = open(path, encoding="utf-8").read()
        has_m = marker in raw
        sha = _hl.sha256(raw.encode("utf-8")).hexdigest()[:12]
        out[bn] = {"ok": has_m, "sha12": sha}
        if has_m:
            ok_cnt += 1
    return {"passed": f"{ok_cnt}/{len(_RULE_FILES)}", "all_ok": ok_cnt == len(_RULE_FILES), "files": out}


def run_selftest() -> int:
    """06·02·01 반례 시험 (실제 큐 파일은 건드리지 않고 임시 폴더에서만 검증)."""
    # 06 반례 1: 남은 안전 후속 작업이 있는데 완료 시도 -> 차단
    g1 = run_close_gate("완료했습니다.", safe_followup_remaining=2)
    assert g1["allowed"] is False and "BLOCK_DONE_FOLLOWUP_LEFT" in g1["blocked_reasons"], f"g1 failed: {g1}"

    # 06 반례 2: 일반 작업인데 불필요 재질문 -> 차단
    g2 = run_close_gate("작업 끝났습니다. 확인할까요?", safe_followup_remaining=0)
    assert g2["allowed"] is False and "BLOCK_UNNECESSARY_REASK" in g2["blocked_reasons"], f"g2 failed: {g2}"

    # 06 예외 허용: 고위험(삭제) 질문 -> 허용
    g3 = run_close_gate("파일 삭제 전 확인할까요?", safe_followup_remaining=0)
    assert g3["allowed"] is True and g3["reask_status"] == "ALLOW_HIGH_RISK_ASK", f"g3 failed: {g3}"

    # 06 정상 완료
    g4 = run_close_gate("검증 완료했습니다.", safe_followup_remaining=0)
    assert g4["allowed"] is True and g4["completion_gate"] == "ALLOW_DONE", f"g4 failed: {g4}"

    # 02 반례: 잔여 4%(사용 96%) 계정은 차단되고 잔여 60% 계정이 우선 배정
    rec = build_assignment_recommendation({
        "codex_gemini": {
            "accounts": {
                "worker_low": {"provider": "codex", "remaining_5h_percent_reported": 4.0, "remaining_7d_percent_reported": 50.0},
                "worker_ok": {"provider": "codex", "remaining_5h_percent_reported": 60.0, "remaining_7d_percent_reported": 70.0},
            }
        }
    }, quota_lock=[])
    assert rec["preferred_worker"] == "worker_ok", f"rec preferred failed: {rec}"
    assert any(b["worker"] == "worker_low" for b in rec["blocked_workers"]), f"rec blocked failed: {rec}"

    # 01 반례: 민감 파일은 수리 건너뛰고 비민감 파일만 백업 후 recheck_at 부여
    with tempfile.TemporaryDirectory() as td:
        wait_d = os.path.join(td, "wait")
        hold_d = os.path.join(td, "hold")
        os.makedirs(wait_d)
        os.makedirs(hold_d)
        safe_fp = os.path.join(wait_d, "safe.md")
        sens_fp = os.path.join(wait_d, "sens.md")
        with open(safe_fp, "w", encoding="utf-8") as f:
            f.write("---\nclaimable: false\n---\n일반 정리 티켓\n")
        with open(sens_fp, "w", encoding="utf-8") as f:
            f.write("---\nclaimable: false\n---\n결제 처리 티켓\n")
        cands = find_expiry_repair_candidates(wait_dir=wait_d, hold_dir=hold_d)
        res = apply_safe_gap_repairs(cands, dry_run=False)
        assert res["repaired_count"] == 1 and res["skipped_sensitive_count"] == 1, f"repair failed: {res}"
        assert "recheck_at:" in open(safe_fp, encoding="utf-8").read(), "safe.md missing recheck_at"
        assert "recheck_at:" not in open(sens_fp, encoding="utf-8").read(), "sens.md should not be modified"
        assert os.path.exists(safe_fp + ".bak_gap_repair"), "backup not created"

    # DB 일꾼 3분류 반례: 중복 담당자 1명·30분 이내 바쁨·초과 응답없음
    _now = 1_800_000_000.0
    wk = classify_workers_from_db([
        ("t1", "worker_a", _now - 600),
        ("t2", "worker_a", _now - 4000),
        ("t3", "worker_b", _now - 3600),
        ("t4", "worker_c", _now - 60),
    ], now_ts=_now, stale_minutes=30)
    assert wk["total"] == 3, f"wk total: {wk}"
    assert sorted(wk["busy"]) == ["worker_a", "worker_c"], f"wk busy: {wk}"
    assert wk["no_reply"] == ["worker_b"], f"wk no_reply: {wk}"
    assert len(wk["busy"]) + len(wk["no_reply"]) == wk["total"], f"wk sum: {wk}"

    print(json.dumps({"ok": True, "tests_passed": 8, "cases": ["06_followup_block", "06_reask_block", "06_high_risk_allow", "06_done_allow", "02_quota_block_and_prefer", "01_safe_repair_with_backup", "01_sensitive_skip", "db_workers_classify"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--close-gate", action="store_true")
    ap.add_argument("--check-text", default="")
    ap.add_argument("--followup", type=int, default=0)
    ap.add_argument("--auto-repair", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(run_selftest())
    sys.exit(main(
        report_text=args.check_text,
        safe_followup_remaining=args.followup,
        enforce_gate=args.close_gate,
        auto_repair=args.auto_repair,
        apply_repair=args.apply,
    ))
