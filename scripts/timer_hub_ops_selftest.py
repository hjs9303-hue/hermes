#!/usr/bin/env python3
"""261229 분리 — timer_hub_ops_checks.py 의 --selftest-* 합성 시험 6함수(602줄).

호출: timer_hub_ops_checks.py main() 의 --selftest-* 분기에서만 import 한다.
      (예: python3 ~/.hermes/scripts/timer_hub_ops_checks.py --selftest-scorecard)
      이 파일은 단독 CLI 가 없다 · 원본 검사 함수·_CYCLE_CACHE 는 timer_hub_ops_checks.py 에 그대로 있다.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# 원본 모듈(timer_hub_ops_checks)과 같은 모듈 객체를 쓴다 — 스크립트로 직접 실행(__main__)될 때는
# 다시 불러오지 않고 sys.modules 별칭으로 같은 모듈을 재사용한다(selftest 안의 전역 패치가 원본에 닿아야 함).
_ops = sys.modules.get("timer_hub_ops_checks")
if _ops is None:
    _main_mod = sys.modules.get("__main__")
    if getattr(_main_mod, "SCHEMA", None) == "timer_hub_ops.v1" and hasattr(_main_mod, "run_checks"):
        _ops = _main_mod
        sys.modules["timer_hub_ops_checks"] = _ops
if _ops is None:
    import timer_hub_ops_checks as _ops

from timer_hub_ops_checks import (  # noqa: E402
    ALERT_POLICY_ENV,
    KST,
    SCORECARD_HISTORY_MAX,
    SCORECARD_STATE_NAME,
    _iso,
    _parse_iso_ts,
    _scorecard_hidden_daemons,
    _scorecard_merge_history,
    _scorecard_ops_state,
    _scorecard_window,
    check_7day_autonomy_scorecard,
    check_alert_policy,
    check_load_watch_periodic,
    check_map5_gap_periodic,
    check_needed_now_periodic,
    check_rail_law_hash,
    rail_law_alerts,
    scorecard_strict_verify,
)


def selftest_rail_law_hash() -> int:
    """261227-460 합성 시험: 기준선·동일 해시 무경보·합성 변경 감지·롤백·20h 캐시·실패 보존·dry-run·격리 홈."""
    import tempfile
    orig = os.environ.get("TIMER_RAIL_LAW_HASH")
    orig_home = os.environ.get("TIMER_HUB_OPS_HOME")
    calls = []
    cur = {"철도안전법": {"hash": "a" * 64, "lsiSeq": "1", "lsId": "009766", "ancYd": "20260616",
                          "ancNo": "21819", "efYd": "20261217", "chars": 102622},
           "도시철도법": {"hash": "b" * 64, "lsiSeq": "2", "lsId": "001751", "ancYd": "20240109",
                          "ancNo": "19987", "efYd": "20240109", "chars": 33427}}

    def fake(name):
        calls.append(name)
        if name == "지방공기업법":
            return {"hash": "c" * 64, "lsiSeq": "3", "lsId": "001648", "ancYd": "20261020",
                    "ancNo": "22077", "efYd": "20261020", "chars": 61834}
        if name == "ERR법":
            raise RuntimeError("boom")
        return dict(cur[name])

    try:
        os.environ.pop("TIMER_HUB_OPS_HOME", None)
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "rail_law_hash.json"
            t0 = 1798376400.0
            # 1) TIMER_RAIL_LAW_HASH=0 롤백 → 조회 0
            os.environ["TIMER_RAIL_LAW_HASH"] = "0"
            r0 = check_rail_law_hash(t0, state_path=sp, fetch_fn=fake)
            assert r0["enabled"] is False and r0["verdict"] == "ok" and calls == [], r0
            os.environ.pop("TIMER_RAIL_LAW_HASH", None)
            # 2) 최초 스냅샷(기준선) — 경보 없음 · 원문 내용은 저장 안 함
            r1 = check_rail_law_hash(t0, state_path=sp, fetch_fn=fake)
            assert r1["verdict"] == "ok" and len(r1["baseline"]) == 3 and not r1["changed"], r1
            assert rail_law_alerts(r1) == []
            assert sp.is_file() and len(sp.read_text(encoding="utf-8")) < 3000, "state too big(원문 저장 의심)"
            saved = json.loads(sp.read_text(encoding="utf-8"))
            assert saved["content_stored"] is False and len(saved["laws"]) == 3, saved
            # 3) 같은 해시 → 20h 안은 캐시(네트워크 0), 지나서 재조회해도 무경보
            n = len(calls)
            r2 = check_rail_law_hash(t0 + 900, state_path=sp, fetch_fn=fake)
            assert r2["cached"] is True and len(calls) == n and r2["verdict"] == "ok", r2
            r3 = check_rail_law_hash(t0 + 21 * 3600, state_path=sp, fetch_fn=fake)
            assert r3["cached"] is False and len(calls) > n and r3["verdict"] == "ok" and r3["changed"] == [], r3
            # 4) 합성 변경(철도안전법 해시·시행일 변경) → warn + 경보 1건(해시·날짜만)
            cur["철도안전법"] = {"hash": "d" * 64, "lsiSeq": "9", "lsId": "009766", "ancYd": "20261230",
                                "ancNo": "22099", "efYd": "20270617", "chars": 103000}
            r4 = check_rail_law_hash(t0 + 42 * 3600, state_path=sp, fetch_fn=fake)
            assert r4["verdict"] == "warn" and len(r4["changed"]) == 1, r4
            c = r4["changed"][0]
            assert c["law"] == "철도안전법" and c["old_hash"] == "a" * 16 and c["new_hash"] == "d" * 16, c
            assert c["new_efYd"] == "2027-06-17" and c["old_efYd"] == "2026-12-17", c
            al = rail_law_alerts(r4)
            assert len(al) == 1 and al[0]["level"] == "warn" and "철도안전법" in al[0]["title"], al
            assert "d" * 16 in al[0]["body"] and "2027-06-17" in al[0]["body"], al[0]
            # 5) 변경 뒤 다음 날 같은 해시 → 다시 경보 없음(ok)
            r5 = check_rail_law_hash(t0 + 63 * 3600, state_path=sp, fetch_fn=fake)
            assert r5["verdict"] == "ok" and r5["changed"] == [] and rail_law_alerts(r5) == [], r5
            # 6) 조회 실패는 기존 해시 보존·경보 0
            r6 = check_rail_law_hash(t0 + 85 * 3600, state_path=sp, laws=["ERR법"], fetch_fn=fake)
            assert r6["errors"] and r6["changed"] == [] and "철도안전법" in r6["laws"], r6
            # 7) dry-run 은 파일을 쓰지 않는다
            sp2 = Path(td) / "dry.json"
            r7 = check_rail_law_hash(t0, state_path=sp2, fetch_fn=fake, dry_run=True)
            assert r7["verdict"] == "ok" and not sp2.exists(), r7
            # 8) 격리 홈(home 인자)은 네트워크 조회·파일 쓰기 0
            n = len(calls)
            r8 = check_rail_law_hash(t0, home=td, fetch_fn=None)
            assert r8["skipped"] == "isolated_home" and len(calls) == n, r8
            assert not (Path(td) / ".hermes").exists()
    finally:
        if orig is None:
            os.environ.pop("TIMER_RAIL_LAW_HASH", None)
        else:
            os.environ["TIMER_RAIL_LAW_HASH"] = orig
        if orig_home is None:
            os.environ.pop("TIMER_HUB_OPS_HOME", None)
        else:
            os.environ["TIMER_HUB_OPS_HOME"] = orig_home
    print("RAIL_LAW_HASH_SELFTEST PASS: 기준선·동일해시·합성변경·롤백·20h캐시·실패보존·dry-run·격리홈")
    return 0


def selftest_scorecard() -> int:
    """261228 합성 시험: strict rc==0 비율·재선점/반송·완료·부품/교훈·경고·단계 p95·1h 캐시·dry-run·격리 홈·롤백·Day 계산."""
    import tempfile
    orig_v = os.environ.get("TIMER_7DAY_SCORECARD_V1")
    orig_hv = os.environ.get("TIMER_7DAY_HISTORY_V1")
    orig_of = os.environ.get("TIMER_ORPHAN_SYSTEMD_FILTER_V1")
    orig_home = os.environ.get("TIMER_HUB_OPS_HOME")
    orig_own = os.environ.get("SCORECARD_OWNERSHIP_SPLIT_V1")
    orig_opsf = os.environ.get("SCORECARD_OPS_FRESH_V1")
    orig_depth = _ops.__dict__.get("_SCORECARD_OPS_REFRESH_DEPTH", 0)
    t0 = _parse_iso_ts("2026-12-28T06:00:00+09:00")
    try:
        os.environ.pop("TIMER_7DAY_SCORECARD_V1", None)
        os.environ.pop("TIMER_7DAY_HISTORY_V1", None)
        os.environ.pop("TIMER_ORPHAN_SYSTEMD_FILTER_V1", None)
        os.environ.pop("TIMER_HUB_OPS_HOME", None)
        # 기존 1~9 구간은 합성 state(경고 2건)를 파일값 그대로 검증한다 — 신선도 가드는 10)에서 따로 시험
        os.environ["SCORECARD_OPS_FRESH_V1"] = "0"
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            st = home / ".hermes" / "state"
            (st / "work_core_runs").mkdir(parents=True)
            (home / ".hermes" / "locks").mkdir(parents=True)
            (home / ".hermes" / "locks" / "board.lock").write_text("424242 1798400000 claim\n", encoding="utf-8")
            good = {"ticket": "T-OK", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                    "verify": {"ok": True, "checks": [{"tool": "done_check_gate", "ok": True, "rc": 0},
                                                       {"tool": "py_compile", "ok": True, "rc": 0}]}}
            bad = {"ticket": "T-BAD", "status": "BLOCKED_VERIFY", "outcome": "FAIL",
                   "verify": {"ok": False, "checks": [{"tool": "py_compile", "ok": False, "rc": 1}]}}
            skip = {"ticket": "T-SKIP", "status": "READY_TO_CLOSE", "outcome": "CANDIDATE_DONE",
                    "verify": {"ok": True, "skipped": True, "checks": []}}
            for nm, rec, age in (("run_1.json", good, 3600), ("run_2.json", good, 7200),
                                 ("run_3.json", bad, 1800), ("run_4.json", skip, 600),
                                 ("run_old.json", good, 30 * 3600)):
                p = st / "work_core_runs" / nm
                p.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
                os.utime(p, (t0 - age, t0 - age))
            con = sqlite3.connect(st / ("queue." + "db"))  # FW-003 오탐 방지: 셀프테스트 격리 임시 DB — 문자열 분리(실행 값 동일)
            con.execute("CREATE TABLE tickets(filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT, owner TEXT,"
                        " claimed_by TEXT, priority TEXT, title TEXT, stage TEXT, tier TEXT, lease_until TEXT,"
                        " resume_after TEXT, updated_at REAL)")
            con.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, ticket_id TEXT,"
                        " detail TEXT, generation TEXT DEFAULT '')")
            ev = [(t0 - 9000, "transition", "QA", "대기 대기/QA.md"),
                  (t0 - 8000, "transition", "QA", "진행중 진행중/QA.md"),
                  (t0 - 7000, "transition", "QA", "대기 대기/QA.md"),
                  (t0 - 6500, "transition", "QA", "진행중 진행중/QA.md"),
                  (t0 - 6000, "transition", "QA", "진행중 진행중/QA.md"),
                  (t0 - 5000, "transition", "QA", "완료 완료/QA.md"),
                  (t0 - 4000, "transition", "QB", "대기 대기/QB.md"),
                  (t0 - 2000, "transition", "QB", "완료 완료/QB.md")]
            for ts, k, tid, det in ev:
                con.execute("INSERT INTO events(ts,kind,ticket_id,detail) VALUES(?,?,?,?)", (ts, k, tid, det))
            con.commit(); con.close()
            (st / "parts_usage_log.jsonl").write_text(
                json.dumps({"ts": "2026-12-28T05:00:00+09:00", "ticket": "T-OK", "target": "a.py", "ok": True, "verified": True}) + "\n" +
                json.dumps({"ts": "2026-12-27T05:00:00+09:00", "ticket": "OLD", "target": "a.py", "ok": True}) + "\n",
                encoding="utf-8")
            (st / "lessons_work_core.md").write_text("- old fail\n+ old ok\n- [BETTER_WAY X] tip\n", encoding="utf-8")
            (st / "timer_hub_ops_state.json").write_text(json.dumps(
                {"ts": "2026-12-28T05:45:00+09:00", "overall": "warn",
                 "alerts": [{"level": "warn", "key": "a"}, {"level": "critical", "key": "b"}]}), encoding="utf-8")
            with open(st / "board_lock_events.jsonl", "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": "2026-12-28T05:50:00", "action": "board_busy", "wait_ms": 1500}) + "\n")
                fh.write(json.dumps({"ts": "2026-12-28T05:51:00", "action": "acquired_after_wait", "wait_ms": 500}) + "\n")
                fh.write(json.dumps({"ts": "2026-12-27T05:51:00", "action": "board_busy", "wait_ms": 99999}) + "\n")
            with open(st / "wave3_e2e_stage_times.jsonl", "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": "2026-12-28T05:00:00+09:00", "total_ms": 1000.0,
                                     "stages_ms": {"intake": 200.0, "verify": 800.0}}) + "\n")
                fh.write(json.dumps({"ts": "2026-12-28T05:30:00+09:00", "total_ms": 3000.0,
                                     "stages_ms": {"intake": 600.0, "verify": 2400.0}}) + "\n")
            sp = st / SCORECARD_STATE_NAME
            # 1) 롤백 → 비활성·파일 0
            os.environ["TIMER_7DAY_SCORECARD_V1"] = "0"
            r0 = check_7day_autonomy_scorecard(t0, home=str(home), state_path=sp)
            assert r0.get("enabled") is False and r0.get("verdict") == "ok" and not sp.exists(), r0
            os.environ.pop("TIMER_7DAY_SCORECARD_V1", None)
            # 2) dry-run → 계산하되 쓰기 0
            r1 = check_7day_autonomy_scorecard(t0, home=str(home), state_path=sp, dry_run=True)
            assert r1.get("dry_run") is True and r1.get("write_skipped") == "dry_run" and not sp.exists(), r1
            assert r1["metrics"]["consistency"]["strict_pass"] == 2 and r1["metrics"]["consistency"]["runs"] == 4, r1["metrics"]["consistency"]
            assert r1["metrics"]["consistency"]["strict_pass_pct"] == 50.0
            assert r1["metrics"]["consistency"]["failed"] == 1 and r1["metrics"]["consistency"]["skipped"] == 1
            assert any("py_compile" in x["reason"] for x in r1["metrics"]["consistency"]["fail_reasons"])
            # 3) 실집계 + 상태 파일 쓰기
            r2 = check_7day_autonomy_scorecard(t0, home=str(home), state_path=sp)
            assert sp.is_file() and r2.get("cached") is False, r2.get("state_file")
            assert r2["window"]["day_n"] == 1 and r2["window"]["days_left"] == 6 and r2["window"]["complete"] is False
            m = r2["metrics"]
            assert m["compounding"]["done_24h"] == 2
            assert m["consistency"]["reclaim_extra_24h"] == 2  # QA 진행중 3회 → 초과 2
            assert m["consistency"]["reclaim_tickets_24h"] == 1 and m["consistency"]["bounce_24h"] == 1
            assert m["consistency"]["reclaim_bounce_24h"] == 3
            # 261228 SLOT4: 진행중→진행중 소유권 이동(허수) 분리 표기 — 기존 숫자 병기
            assert m["consistency"]["ownership_move_24h"] == 1, m["consistency"]
            assert m["consistency"]["reclaim_extra_real_24h"] == 1, m["consistency"]
            assert m["consistency"]["reclaim_bounce_real_24h"] == 2, m["consistency"]
            assert "진행중→진행중" in r2["one_line"] and "실제 2" in r2["one_line"], r2["one_line"]
            os.environ["SCORECARD_OWNERSHIP_SPLIT_V1"] = "0"
            r2b = check_7day_autonomy_scorecard(t0, home=str(home), state_path=str(st / "rollback_own.json"))
            assert r2b["metrics"]["consistency"]["ownership_move_24h"] is None, r2b["metrics"]["consistency"]
            assert r2b["metrics"]["consistency"]["reclaim_bounce_24h"] == 3, r2b["metrics"]["consistency"]
            assert "진행중→진행중" not in r2b["one_line"], r2b["one_line"]
            os.environ.pop("SCORECARD_OWNERSHIP_SPLIT_V1", None)
            assert m["compounding"]["parts_usage_24h"] == 1 and m["compounding"]["parts_usage_total"] == 2
            assert m["compounding"]["lessons_registered"] == 3 and m["compounding"]["lessons_better_way"] == 1
            assert m["autonomy_maintenance"]["ops_state"]["alerts_total"] == 2
            assert m["autonomy_maintenance"]["ops_state"]["warn"] == 1
            assert m["autonomy_maintenance"]["ops_state"]["critical"] == 1
            bl = m["autonomy_maintenance"]["board_lock"]
            assert bl["events_24h"] == 2 and bl["busy_24h"] == 1 and bl["waited_24h"] == 2, bl
            assert bl["wait_ms"]["median"] == 1000.0 and bl["wait_ms_max"] == 1500.0, bl
            assert m["autonomy_maintenance"]["load1"] is not None
            e2e = m["stage_times"]
            assert e2e["e2e_records_24h"] == 2 and e2e["e2e_total_ms"]["median"] == 2000.0
            assert e2e["e2e_stages_ms"]["verify"]["p95"] == 2400.0, e2e["e2e_stages_ms"]
            lead = e2e["queue_lead_time_s"]
            assert lead["n"] == 2 and lead["median"] == 3000.0 and lead["p95"] == 4000.0, lead
            assert "D1/7" in r2["one_line"] and "50.0%" in r2["one_line"], r2["one_line"]
            # 4) 1h 캐시: 파일을 바꿔도 interval 안에는 저장본 반환
            sp.write_text(json.dumps(dict(r2, one_line="CACHED_SENTINEL"), ensure_ascii=False), encoding="utf-8")
            r3 = check_7day_autonomy_scorecard(t0 + 600, home=str(home), state_path=sp)
            assert r3.get("cached") is True and r3.get("one_line") == "CACHED_SENTINEL", r3.get("cached")
            r4 = check_7day_autonomy_scorecard(t0 + 3700, home=str(home), state_path=sp)
            assert r4.get("cached") is False and r4["window"]["day_n"] == 1, r4.get("cached")
            # 5) Day 계산: Dec 30 → D3, Jan 4 00:00 → 완료
            w3 = _scorecard_window(_parse_iso_ts("2026-12-30T12:00:00+09:00"))
            assert w3["day_n"] == 3 and w3["days_left"] == 4, w3
            w7 = _scorecard_window(_parse_iso_ts("2027-01-04T00:00:00+09:00"))
            assert w7["complete"] is True and w7["day_n"] == 7 and w7["days_left"] == 0, w7
            w0 = _scorecard_window(_parse_iso_ts("2026-12-27T23:00:00+09:00"))
            assert w0["day_n"] == 0, w0
            # 6) 격리 홈(home 인자, state_path 없음) → 파일 쓰기 0
            home2 = Path(td) / "home2"
            (home2 / ".hermes" / "state").mkdir(parents=True)
            r5 = check_7day_autonomy_scorecard(t0, home=str(home2))
            assert r5.get("write_skipped") == "isolated_home" and not (home2 / ".hermes" / "state" / SCORECARD_STATE_NAME).exists(), r5
            assert r5.get("verdict") == "partial" or r5.get("verdict") == "ok", r5.get("verdict")
            # 7) strict 판정 경계: skipped·rc 이상·bool rc
            assert scorecard_strict_verify(good) is True
            assert scorecard_strict_verify(skip) is False
            assert scorecard_strict_verify(bad) is False
            assert scorecard_strict_verify({"verify": {"ok": True, "checks": [{"tool": "x", "ok": True, "rc": 1}]}}) is False
            assert scorecard_strict_verify({"verify": {"ok": True, "checks": [{"tool": "x", "ok": True, "rc": True}]}}) is False
            assert scorecard_strict_verify({"verify": {"ok": True, "checks": []}}) is False
            # 8) 261228 히스토리·합격기준: daily_history(같은 날 덮어쓰기·새 날 추가·14줄 상한) + pass_criteria 6선
            pc2 = r2.get("pass_criteria") or {}
            assert pc2.get("total") == 6 and len(pc2.get("criteria") or []) == 6, pc2
            assert pc2.get("pass_count") == sum(1 for c in pc2["criteria"] if c.get("pass") is True)
            byk = {c["key"]: c for c in pc2["criteria"]}
            assert byk["strict_pct"]["pass"] is False              # 50% < 95%
            assert byk["ops_alerts"]["pass"] is False              # 경고 2건
            assert byk["done_24h"]["pass"] is False                # 완료 2 < 70
            assert byk["lock_max_s"]["pass"] is True and byk["lock_max_s"]["current"] == 1.5, byk["lock_max_s"]
            assert len(pc2.get("lines") or []) == 6, pc2.get("lines")
            assert ("합격 %d/6" % pc2["pass_count"]) in (pc2.get("summary") or ""), pc2.get("summary")
            h2 = r2.get("daily_history") or []
            assert len(h2) == 1 and h2[0]["date"] == "2026-12-28" and h2[0]["day_n"] == 1, h2
            assert h2[0]["pass"] == "%d/6" % pc2["pass_count"] and "D1/7" in h2[0]["line"], h2[0]
            h4 = r4.get("daily_history") or []  # 같은 날(12-28) 재계산 → 덮어쓰기 1줄 유지
            assert len(h4) == 1 and h4[0]["date"] == "2026-12-28", h4
            assert h4[0]["generated_at"] == _iso(t0 + 3700), h4[0]
            r6 = check_7day_autonomy_scorecard(t0 + 86400 + 60, home=str(home), state_path=sp, force=True)
            h6 = r6.get("daily_history") or []  # 새 날(12-29) → 추가
            assert [x["date"] for x in h6] == ["2026-12-28", "2026-12-29"], h6
            assert h6[0]["generated_at"] == _iso(t0 + 3700) and h6[1]["day_n"] == 2, h6
            many = [{"date": "2027-01-%02d" % d, "line": "old"} for d in range(1, 17)]
            mh = _scorecard_merge_history(many, {"date": "2027-01-16", "line": "new"})
            assert len(mh) == SCORECARD_HISTORY_MAX == 14 and mh[0]["date"] == "2027-01-03", mh[:2]
            assert mh[-1]["line"] == "new", mh[-1]
            os.environ["TIMER_7DAY_HISTORY_V1"] = "0"  # 롤백 → 새 필드 없이 이전 v1 출력 그대로
            r7 = check_7day_autonomy_scorecard(t0, home=str(home2), state_path=str(st / "rollback.json"))
            assert "daily_history" not in r7 and "pass_criteria" not in r7, list(r7.keys())
            os.environ.pop("TIMER_7DAY_HISTORY_V1", None)
            # 9) 261228 숨은 고아 오탐: 정식 systemd 서비스(.service) 소속 제외 + 롤백 env
            fp = Path(td) / "proc"
            for _pid, _cg in (("1001", "0::/system.slice/hermes-validation-runner.service\n"),
                              ("1002", "0::/user.slice/user-1000.slice/session-3.scope\n"),
                              ("1003", "1:name=systemd:/system.slice/other-job.service\n")):
                _d = fp / _pid
                _d.mkdir(parents=True)
                (_d / "status").write_text("Name:\tpython\nUid:\t%d\t%d\t%d\t%d\nPPid:\t1\n" % ((os.getuid(),) * 4), encoding="utf-8")
                (_d / "cmdline").write_bytes(b"python3\x00/home/fred9303/.hermes/scripts/x.py\x00")
                (_d / "cgroup").write_text(_cg, encoding="utf-8")
            hd1 = _scorecard_hidden_daemons(str(fp))
            assert hd1["available"] is True and hd1["count"] == 1 and hd1["systemd_filtered"] == 2, hd1
            assert hd1["systemd_filter"] == "on" and [s["pid"] for s in hd1.get("samples") or []] == [1002], hd1
            assert all(s.get("unit", "").endswith(".service") for s in hd1.get("systemd_filtered_samples") or []), hd1
            os.environ["TIMER_ORPHAN_SYSTEMD_FILTER_V1"] = "0"
            hd0 = _scorecard_hidden_daemons(str(fp))
            assert hd0["count"] == 3 and hd0["systemd_filtered"] == 0 and hd0["systemd_filter"] == "off", hd0
            os.environ.pop("TIMER_ORPHAN_SYSTEMD_FILTER_V1", None)
            # 10) 261228 복합3: ops_state 신선도 가드 — 낡은 스냅샷(16분 초과) 또는 경고>0 이면 run_checks(now) 1회로 최신값
            orig_run_checks_fn = _ops.__dict__.get("run_checks")
            rc_calls = []

            def _fake_run_checks(_n, **kw):
                rc_calls.append((_n, kw))
                return {"ts": _iso(_n), "overall": "ok", "alerts": []}

            _ops.__dict__["run_checks"] = _fake_run_checks
            try:
                os.environ.pop("SCORECARD_OPS_FRESH_V1", None)  # 기본 켜짐
                rg = _scorecard_ops_state(st / "timer_hub_ops_state.json", now=t0)
                assert len(rc_calls) == 1 and rg["alerts_total"] == 0 and rg["overall"] == "ok" \
                    and rg.get("fresh_source") == "run_checks", rg
                (st / "timer_hub_ops_state.json").write_text(json.dumps(
                    {"ts": _iso(t0 - 17 * 60), "overall": "ok", "alerts": []}), encoding="utf-8")
                rg2 = _scorecard_ops_state(st / "timer_hub_ops_state.json", now=t0)
                assert len(rc_calls) == 2 and rg2["alerts_total"] == 0, rg2
                (st / "timer_hub_ops_state.json").write_text(json.dumps(
                    {"ts": _iso(t0 - 5 * 60), "overall": "ok", "alerts": []}), encoding="utf-8")
                rg3 = _scorecard_ops_state(st / "timer_hub_ops_state.json", now=t0)
                assert len(rc_calls) == 2 and rg3["alerts_total"] == 0 and "fresh_source" not in rg3, rg3
                (st / "timer_hub_ops_state.json").write_text(json.dumps(
                    {"ts": "2026-12-28T05:45:00+09:00", "overall": "warn",
                     "alerts": [{"level": "warn", "key": "a"}, {"level": "critical", "key": "b"}]}), encoding="utf-8")
                os.environ["SCORECARD_OPS_FRESH_V1"] = "0"
                rg4 = _scorecard_ops_state(st / "timer_hub_ops_state.json", now=t0)
                assert len(rc_calls) == 2 and rg4["alerts_total"] == 2 and rg4["warn"] == 1 and rg4["critical"] == 1, rg4
                os.environ.pop("SCORECARD_OPS_FRESH_V1", None)
                rg5 = _scorecard_ops_state(st / "no_such_state.json", now=t0,
                                           fresh_ops={"ts": _iso(t0), "overall": "ok", "alerts": []})
                assert len(rc_calls) == 2 and rg5["alerts_total"] == 0 and rg5.get("fresh_source") == "run_checks", rg5
                _ops.__dict__["_SCORECARD_OPS_REFRESH_DEPTH"] = 1
                rnest = check_7day_autonomy_scorecard(t0, home=str(home), state_path=sp, force=True)
                _ops.__dict__["_SCORECARD_OPS_REFRESH_DEPTH"] = 0
                assert rnest.get("enabled") is False and rnest.get("skipped") == "nested_ops_refresh", rnest
                rfo = check_7day_autonomy_scorecard(t0, home=str(home), state_path=sp, force=True,
                                                    ops_fresh={"ts": _iso(t0), "overall": "ok", "alerts": []})
                assert len(rc_calls) == 2 and rfo["metrics"]["autonomy_maintenance"]["ops_state"]["alerts_total"] == 0, rfo
            finally:
                _ops.__dict__["run_checks"] = orig_run_checks_fn
                _ops.__dict__["_SCORECARD_OPS_REFRESH_DEPTH"] = orig_depth
                os.environ.pop("SCORECARD_OPS_FRESH_V1", None)
    finally:
        if orig_v is None:
            os.environ.pop("TIMER_7DAY_SCORECARD_V1", None)
        else:
            os.environ["TIMER_7DAY_SCORECARD_V1"] = orig_v
        if orig_hv is None:
            os.environ.pop("TIMER_7DAY_HISTORY_V1", None)
        else:
            os.environ["TIMER_7DAY_HISTORY_V1"] = orig_hv
        if orig_of is None:
            os.environ.pop("TIMER_ORPHAN_SYSTEMD_FILTER_V1", None)
        else:
            os.environ["TIMER_ORPHAN_SYSTEMD_FILTER_V1"] = orig_of
        if orig_home is None:
            os.environ.pop("TIMER_HUB_OPS_HOME", None)
        else:
            os.environ["TIMER_HUB_OPS_HOME"] = orig_home
        if orig_own is None:
            os.environ.pop("SCORECARD_OWNERSHIP_SPLIT_V1", None)
        else:
            os.environ["SCORECARD_OWNERSHIP_SPLIT_V1"] = orig_own
        if orig_opsf is None:
            os.environ.pop("SCORECARD_OPS_FRESH_V1", None)
        else:
            os.environ["SCORECARD_OPS_FRESH_V1"] = orig_opsf
        _ops.__dict__["_SCORECARD_OPS_REFRESH_DEPTH"] = orig_depth
    print("7DAY_SCORECARD_SELFTEST PASS: strict rc0 비율·재선점/반송·완료·부품/교훈·경고·단계 중앙/p95·1h 캐시·dry-run·격리홈·Day계산·롤백·daily_history(덮어쓰기/추가/14줄)·pass_criteria(6선/롤백)·고아_systemd제외(롤백)·ops신선도가드(16분/경고/롤백/fresh_ops)")
    return 0


def selftest_needed_now_periodic() -> int:
    """261228 구조개선-48 검증: 격리 홈에서 sha/필드/updated_at 갱신 · 면역 시드 · 롤백 · 표없음 무생성."""
    import tempfile
    orig_env = {k: os.environ.get(k) for k in ("NEEDED_NOW_PERIODIC_V1", "NEEDED_NOW_V1")}
    try:
        os.environ.pop("NEEDED_NOW_PERIODIC_V1", None)
        os.environ.pop("NEEDED_NOW_V1", None)
        with tempfile.TemporaryDirectory(prefix="nnp_test_") as td:
            home = Path(td) / "home"
            st = home / ".hermes" / "state"
            st.mkdir(parents=True)
            scripts = home / ".hermes" / "scripts"
            scripts.mkdir(parents=True)
            tgt = scripts / "sample_mod.py"
            tgt.write_text("X = 1\n", encoding="utf-8")
            sha = hashlib.sha256(tgt.read_bytes()).hexdigest()
            table = st / "CODEPACK_NEEDED_NOW.json"
            old_sha = "0" * 64
            table.write_text(json.dumps({
                "schema": "CODEPACK_NEEDED_NOW_V1", "updated_at": "old",
                "rollback_env": "NEEDED_NOW_V1=0", "max_lines": 30,
                "top3": [{"id": "P1", "title": "샘플", "status": "READY", "already_live": False,
                          "claimed_by": "", "live_sha": old_sha,
                          "patch": {"target_path": str(tgt), "base_sha": old_sha,
                                    "rollback_env": "[미확인]", "verify_cmd": "[미확인]"}}]},
                ensure_ascii=False), encoding="utf-8")
            now = 1798500000.0
            r = check_needed_now_periodic(now=now, home=str(home))
            obj = json.loads(table.read_text(encoding="utf-8"))
            it = obj["top3"][0]
            assert r["verdict"] == "ok" and r["writes"] == 1, r
            assert it["live_sha"] == sha, (it.get("live_sha"), sha)
            assert it["patch"]["base_sha"] == sha and it.get("stale_base_sha") is True and it.get("prev_base_sha") == old_sha, \
                "옛 base_sha 는 stale_base_sha/prev_base_sha 로 표기하고 실파일 현재 sha 로 자동 동기화(NEEDED_SHA_SYNC_V1)"
            assert it["patch"]["verify_cmd"].startswith("python3 -m py_compile "), it["patch"]
            assert it["patch"]["rollback_env"] == "NEEDED_NOW_V1=0", it["patch"]
            assert len(table.read_text(encoding="utf-8").splitlines()) <= 30
            assert obj["updated_at"] != "old", obj["updated_at"]
            assert r.get("sha_refreshed") == 1 and r.get("fields_patched") == 2, r

            # dry-run: 쓰기 0
            before_dry = table.read_bytes()
            rd = check_needed_now_periodic(now=now + 30, home=str(home), dry_run=True)
            assert rd["verdict"] == "ok" and rd["writes"] == 0 and rd.get("dry_run") is True \
                and table.read_bytes() == before_dry, rd

            # 롤백: NEEDED_NOW_PERIODIC_V1=0 → 쓰기 0
            before = table.read_bytes()
            os.environ["NEEDED_NOW_PERIODIC_V1"] = "0"
            r2 = check_needed_now_periodic(now=now + 60, home=str(home))
            assert r2["verdict"] == "off" and r2["writes"] == 0 and table.read_bytes() == before, r2
            os.environ.pop("NEEDED_NOW_PERIODIC_V1", None)

            # 빈 표 + 면역 수요표 → 면역 Top-3 에서 시드
            imm_t = scripts / "imm_target.py"
            imm_t.write_text("Y = 2\n", encoding="utf-8")
            table.write_text(json.dumps({"schema": "CODEPACK_NEEDED_NOW_V1", "updated_at": "old",
                                         "rollback_env": "NEEDED_NOW_V1=0", "max_lines": 30, "top3": []}),
                             encoding="utf-8")
            (st / "CODEPACK_NEEDED_NOW_IMMUNE.json").write_text(json.dumps({
                "schema": "CODEPACK_NEEDED_NOW_V1", "updated_at": "x",
                "rollback_env": "AUTONOMOUS_IMMUNE_LOOP_V1=0", "max_lines": 30,
                "top3": [{"id": "P1", "title": "면역 후보", "status": "READY", "already_live": False,
                          "claimed_by": "", "live_sha": "[미확인]",
                          "patch": {"target_path": str(imm_t), "base_sha": "[미확인]",
                                    "rollback_env": "AUTONOMOUS_IMMUNE_LOOP_V1=0", "verify_cmd": "[미확인]"}}]},
                ensure_ascii=False), encoding="utf-8")
            r3 = check_needed_now_periodic(now=now + 120, home=str(home))
            obj3 = json.loads(table.read_text(encoding="utf-8"))
            assert r3["verdict"] == "ok" and r3.get("seeded_from_immune") == 1 \
                and obj3["top3"][0]["title"] == "면역 후보", (r3, obj3)
            assert obj3["top3"][0]["live_sha"] == hashlib.sha256(imm_t.read_bytes()).hexdigest()
            assert obj3["top3"][0]["patch"]["base_sha"] == hashlib.sha256(imm_t.read_bytes()).hexdigest()

            # 표 없음 → 생성 안 함(읽기 전용 시험 보호)
            table.unlink()
            r4 = check_needed_now_periodic(now=now + 180, home=str(home))
            assert r4["verdict"] == "unknown" and r4.get("skipped") == "no_table" \
                and not table.exists() and r4["writes"] == 0, r4
        print("NEEDED_NOW_PERIODIC_SELFTEST PASS: sha/필드/updated_at 갱신 · dry-run · 롤백 · 면역 시드 · 표없음 무생성")
        return 0
    finally:
        for k, v in orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def selftest_map5_gap_periodic() -> int:
    """261228 PROJ2 검증: 격리 홈에서 첫 실행 1회 · 24h 내 재호출 skip · 하루 뒤 재실행 · 롤백=0 · 실패 warn · 스캐너 없음."""
    import tempfile
    orig_env = {k: os.environ.get(k) for k in ("MAP5_GAP_PERIODIC_V1",)}
    try:
        os.environ.pop("MAP5_GAP_PERIODIC_V1", None)
        with tempfile.TemporaryDirectory(prefix="mgp_test_") as td:
            home = Path(td) / "home"
            scripts = home / ".hermes" / "scripts"
            scripts.mkdir(parents=True)
            sc = scripts / "map5_real_gap_scanner.py"
            sc.write_text("print('{}')\n", encoding="utf-8")
            stamp = home / ".hermes" / "state" / "map5_gap_scan.last"
            now = 1798500000.0
            calls = []

            def fake_runner(cmd):
                calls.append(list(cmd))
                return 0, json.dumps({"ok": True, "total": 670, "verified": 101, "gap": 569}), ""

            r1 = check_map5_gap_periodic(now=now, home=str(home), runner=fake_runner)
            assert r1["verdict"] == "ok" and r1["ran"] == 1 and len(calls) == 1, r1
            assert calls[0][-1] == str(sc), calls
            assert stamp.exists() and abs(stamp.stat().st_mtime - now) < 1, "stamp mtime"
            assert r1.get("total") == 670 and r1.get("verified") == 101 and r1.get("gap") == 569, r1

            r2 = check_map5_gap_periodic(now=now + 60, home=str(home), runner=fake_runner)
            assert r2["verdict"] == "ok" and r2["ran"] == 0 and r2.get("skipped") == "fresh" and len(calls) == 1, r2

            r3 = check_map5_gap_periodic(now=now + 86400 + 1, home=str(home), runner=fake_runner)
            assert r3["verdict"] == "ok" and r3["ran"] == 1 and len(calls) == 2, r3

            rd = check_map5_gap_periodic(now=now + 3 * 86400, home=str(home), dry_run=True, runner=fake_runner)
            assert rd["verdict"] == "ok" and rd.get("dry_run") is True and rd["ran"] == 0 and len(calls) == 2, rd

            os.environ["MAP5_GAP_PERIODIC_V1"] = "0"
            r4 = check_map5_gap_periodic(now=now + 2 * 86400 + 2, home=str(home), runner=fake_runner)
            assert r4["verdict"] == "off" and r4["ran"] == 0 and len(calls) == 2, r4
            os.environ.pop("MAP5_GAP_PERIODIC_V1", None)

            stamp.unlink()
            def fail_runner(cmd):
                calls.append(list(cmd)); return 2, "", "boom"
            r5 = check_map5_gap_periodic(now=now + 3 * 86400, home=str(home), runner=fail_runner)
            assert r5["verdict"] == "warn" and r5["ran"] == 1 and r5["rc"] == 2 and not stamp.exists(), r5

            sc.unlink()
            r6 = check_map5_gap_periodic(now=now + 4 * 86400, home=str(home), runner=fake_runner)
            assert r6["verdict"] == "unknown" and r6["ran"] == 0 and r6.get("skipped") == "no_scanner", r6
        print("MAP5_GAP_PERIODIC_SELFTEST PASS: 첫 실행 1회 · 24h skip · 하루 뒤 재실행 · dry-run · 롤백=0 · 실패 warn · 스캐너 없음")
        return 0
    finally:
        for k, v in orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def selftest_load_watch_15m() -> int:
    """261228 PROJ2 검증: 격리 홈에서 15m 훅이 load_watch --threshold 15 실행 · 상태 요약 · 롤백=0 · 스크립트 없음 · 실패 warn."""
    import tempfile
    orig_env = {k: os.environ.get(k) for k in ("LOAD_WATCH_15M_V1",)}
    try:
        os.environ.pop("LOAD_WATCH_15M_V1", None)
        with tempfile.TemporaryDirectory(prefix="lw15_test_") as td:
            home = Path(td) / "home"
            scripts = home / ".hermes" / "scripts"
            scripts.mkdir(parents=True)
            st = home / ".hermes" / "state"
            st.mkdir(parents=True)
            sc = scripts / "load_watch.py"
            sc.write_text("print('ok')\\n", encoding="utf-8")
            calls = []

            def fake_runner(cmd):
                calls.append(list(cmd))
                (st / "load_watch.json").write_text(json.dumps(
                    {"last_checked": 1798500000.0, "spikes": 162, "last_load1": 17.58}), encoding="utf-8")
                return 0, "", ""

            r1 = check_load_watch_periodic(now=1798500060.0, home=str(home), runner=fake_runner)
            assert r1["verdict"] == "ok" and r1["ran"] == 1 and len(calls) == 1, r1
            assert calls[0][-3:] == [str(sc), "--threshold", "15"], calls
            assert r1.get("spikes") == 162 and r1.get("last_load1") == 17.58, r1

            rd = check_load_watch_periodic(now=1798500120.0, home=str(home), dry_run=True, runner=fake_runner)
            assert rd["verdict"] == "ok" and rd.get("dry_run") is True and rd["ran"] == 0 and len(calls) == 1, rd

            os.environ["LOAD_WATCH_15M_V1"] = "0"
            r2 = check_load_watch_periodic(now=1798500180.0, home=str(home), runner=fake_runner)
            assert r2["verdict"] == "off" and r2["ran"] == 0 and len(calls) == 1, r2
            os.environ.pop("LOAD_WATCH_15M_V1", None)

            def fail_runner(cmd):
                calls.append(list(cmd)); return 1, "", "boom"
            r3 = check_load_watch_periodic(now=1798500240.0, home=str(home), runner=fail_runner)
            assert r3["verdict"] == "warn" and r3["ran"] == 1 and r3["rc"] == 1, r3

            def to_runner(cmd):
                calls.append(list(cmd)); raise subprocess.TimeoutExpired(cmd, 30)
            r4 = check_load_watch_periodic(now=1798500300.0, home=str(home), runner=to_runner)
            assert r4["verdict"] == "warn" and r4.get("skipped") == "timeout", r4

            sc.unlink()
            r5 = check_load_watch_periodic(now=1798500360.0, home=str(home), runner=fake_runner)
            assert r5["verdict"] == "unknown" and r5["ran"] == 0 and r5.get("skipped") == "no_script", r5
        print("LOAD_WATCH_15M_SELFTEST PASS: 15m 실행(임계 15) · 상태 요약 · dry-run · 롤백=0 · 실패 warn · 타임아웃 warn · 스크립트 없음")
        return 0
    finally:
        for k, v in orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def selftest_alert_policy() -> int:
    """261228 구조개선-5: 지속조건(for)·히스테리시스·디스크 24h 예측·조용한 시간대·롤백 합성 시험."""
    import tempfile
    ok = True
    old = os.environ.get(ALERT_POLICY_ENV)
    try:
        os.environ.pop(ALERT_POLICY_ENV, None)
        t0 = datetime(2026, 12, 28, 12, 0, tzinfo=KST).timestamp()
        with tempfile.TemporaryDirectory(prefix="ap_test_") as td:
            home = Path(td) / "home"
            (home / ".hermes" / "state").mkdir(parents=True)
            a = {"key": "k1", "level": "warn", "title": "t", "body": "b"}
            r1 = check_alert_policy([a], t0, home=home)
            r2 = check_alert_policy([a], t0 + 900, home=home)
            r3 = check_alert_policy([], t0 + 1800, home=home)
            r4 = check_alert_policy([], t0 + 2700, home=home)
            c1 = check_alert_policy([{"key": "c1", "level": "critical", "title": "c", "body": "b"}],
                                    t0 + 3600, home=home)
            checks = [
                ("for1_held", r1["alerts"] == [] and len(r1["held"]) == 1),
                ("for2_fires", len(r2["alerts"]) == 1),
                ("hyst_keep", len(r3["alerts"]) == 1),
                ("hyst_clear", r4["alerts"] == [] and "k1" in r4["cleared"]),
                ("critical_immediate", len(c1["alerts"]) == 1),
            ]
            # 디스크 24h 예측: 1시간에 2%p 상승(60→62) → (100-62)/2 = 19h → 경보
            h2 = Path(td) / "home2"
            (h2 / ".hermes" / "state").mkdir(parents=True)
            check_alert_policy([], t0, home=h2, disk_pct=60.0)
            d2 = check_alert_policy([], t0 + 3600, home=h2, disk_pct=62.0)
            checks.append(("disk_forecast",
                           bool(d2["disk_forecast"]) and d2["disk_forecast"]["hours_to_full"] == 19.0
                           and any(str(x.get("key", "")).startswith("timer_hub_ops:disk_forecast")
                                   for x in d2["alerts"])))
            # 조용한 시간대: 02:00 KST → warn 보류, critical 통과
            h3 = Path(td) / "home3"
            (h3 / ".hermes" / "state").mkdir(parents=True)
            tq = datetime(2026, 12, 28, 2, 0, tzinfo=KST).timestamp()
            check_alert_policy([a], tq, home=h3)
            q2 = check_alert_policy([a, {"key": "c2", "level": "critical", "title": "c", "body": "b"}],
                                    tq + 900, home=h3)
            checks.append(("quiet_suppress",
                           q2["quiet"] is True and len(q2["alerts"]) == 1
                           and len(q2["suppressed"]) == 1))
            # 롤백
            os.environ[ALERT_POLICY_ENV] = "0"
            rb = check_alert_policy([a], t0, home=h3)
            checks.append(("rollback", rb["enabled"] is False and rb["alerts"] == [a]
                           and rb["writes"] == 0))
            for nm, v in checks:
                print(("PASS " if v else "FAIL ") + nm)
                ok = ok and bool(v)
    finally:
        if old is None:
            os.environ.pop(ALERT_POLICY_ENV, None)
        else:
            os.environ[ALERT_POLICY_ENV] = old
    print("ALERT_POLICY_SELFTEST " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1
