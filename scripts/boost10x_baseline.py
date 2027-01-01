#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""boost10x_baseline.py — 261228-BOOST10X1 「10배 부스트」 1차 목표 기준선 측정기 (0원 · 읽기 전용)

한 줄 요약: "일꾼 직접일 90% 줄이기 5가지"가 실제로 얼마나 돌고 있는지 이미 쌓인 기록만 세어
           하루 1번 기준선 숫자로 남긴다. (LLM 0회 · 네트워크 0 · 삭제 0 · 기존 파일 수정 0)

읽는 정본(모두 읽기 전용, 없으면 0/빈값으로 계속):
  ~/.hermes/state/router5_ledger.jsonl       intake 5단 라우터 계측 (zero_token 비율)
  ~/.hermes/scripts/zero_script_hits.jsonl   zero_script_router 매칭 기록
  ~/.hermes/state/zero_router_consume.jsonl  SAFE_ALLOWLIST 실소비 영수증
  ~/.hermes/logs/hermes_zero_token_runner.log 10분 무토큰 러너 로그
  ~/.hermes/state/board_lock_events.jsonl    board.lock 대기·보유 시간
  ~/.hermes/state/fast_close_exit_index.json 완료 전용 출구 영수증 색인
  ~/.hermes/state/prepass_pack_log.jsonl     0토큰 레시피 prepass 절감(slot_saved)
  ~/.hermes/state/support_recipe_stats.json  레시피 사용 통계
  ~/.hermes/state/success_patterns.json      성공 조건 추출(impact_sim_and_success_patterns)
  ~/.hermes/state/ghost_claim_guard.json     실제 실행 확인 임대(유령 0) 상태
  ~/.hermes/state/load_state.json            부하 밴드·레인 상한
  ~/.hermes/state/autonomy_7day_scorecard.json  7일 자립 성적표(완료 수)

쓰기: 결과 1건 ~/.hermes/state/boost10x_baseline.json (원자적 교체) + 한 줄 ~/.hermes/state/boost10x_baseline.jsonl
롤백(1초): BOOST10X_BASELINE_V1=0 → 아무것도 읽지 않고 skipped JSON, rc=0
수동 실행:
  python3 boost10x_baseline.py [--window-hours 24] [--json] [--dry-run] [--out PATH]
  python3 boost10x_baseline.py --selftest
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import tempfile
import time

VERSION = "1.0.0"
SCHEMA = "boost10x_baseline.v1"
ROLLBACK_ENV = "BOOST10X_BASELINE_V1"
KST = dt.timezone(dt.timedelta(hours=9))

DEFAULT_HERMES = os.path.expanduser("~/.hermes")


def _flag_on():
    return os.environ.get(ROLLBACK_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _pct(a, b):
    return round((a / b) * 100.0, 1) if b else 0.0


def _pctile(sorted_vals, q):
    if not sorted_vals:
        return 0
    i = int(len(sorted_vals) * q)
    i = min(i, len(sorted_vals) - 1)
    return sorted_vals[i]


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _iter_jsonl(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if isinstance(obj, dict):
                    yield obj
    except OSError:
        return


def _iso_ts_to_epoch(s):
    """'2026-12-29T08:52:12' 또는 '...+09:00' → epoch. 실패는 None."""
    try:
        t = str(s or "").strip()
        if not t:
            return None
        if t.endswith("Z"):
            t = t[:-1] + "+00:00"
        d = dt.datetime.fromisoformat(t)
        if d.tzinfo is None:
            d = d.replace(tzinfo=KST)
        return d.timestamp()
    except Exception:
        return None


def collect(hermes_home=None, window_hours=24, now=None):
    """기준선 숫자만 모은다(읽기 전용)."""
    home = hermes_home or os.path.expanduser("~/.hermes")
    state = os.path.join(home, "state")
    scripts = os.path.join(home, "scripts")
    logs = os.path.join(home, "logs")
    now = float(now if now is not None else time.time())
    win = float(window_hours) * 3600.0
    lo = now - win

    out = {
        "schema": SCHEMA,
        "version": VERSION,
        "generated_at": dt.datetime.fromtimestamp(now, KST).isoformat(timespec="seconds"),
        "window_hours": float(window_hours),
        "home": home,
        "files": {},
    }

    # ── 1. 무토큰 고속 처리선 ────────────────────────────────────────
    led_path = os.path.join(state, "router5_ledger.jsonl")
    led_total = led_zero = led_skip = led_stale = led_reused = led_llm = led_all = 0
    for r in _iter_jsonl(led_path):
        led_all += 1
        ts = r.get("ts")
        if not isinstance(ts, (int, float)) or ts < lo:
            continue
        led_total += 1
        if r.get("zero_token"):
            led_zero += 1
        if r.get("skip_research"):
            led_skip += 1
        if r.get("llm_proxy_needed"):
            led_llm += 1
        st = str(r.get("research_status") or "")
        if st == "STALE":
            led_stale += 1
        elif st == "REUSED":
            led_reused += 1

    hits_path = os.path.join(scripts, "zero_script_hits.jsonl")
    hits_calls = hits_hit = hits_all = 0
    for r in _iter_jsonl(hits_path):
        hits_all += 1
        ts = r.get("ts")
        if not isinstance(ts, (int, float)) or ts < lo:
            continue
        hits_calls += 1
        try:
            if int(r.get("count") or 0) > 0:
                hits_hit += 1
        except Exception:
            pass

    cons_path = os.path.join(state, "zero_router_consume.jsonl")
    cons_total = cons_24 = 0
    for r in _iter_jsonl(cons_path):
        cons_total += 1
        ts = r.get("ts")
        if isinstance(ts, (int, float)) and ts >= lo:
            cons_24 += 1

    run_path = os.path.join(logs, "hermes_zero_token_runner.log")
    run_lines = run_ok = run_fail = 0
    last_run = None
    try:
        with open(run_path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                ts = _iso_ts_to_epoch(line[:19])
                if ts is None:
                    continue
                if ts >= lo:
                    run_lines += 1
                    run_ok += line.count(":성공")
                    run_fail += line.count(":실패")
                last_run = ts
    except OSError as _silent_e:
        print("[silent-io] scripts/boost10x_baseline.py:179 %r" % (_silent_e,), file=sys.stderr)

    out["files"]["router5_ledger"] = {"path": led_path, "exists": os.path.isfile(led_path)}
    out["items"] = {
        "1_zero_token_lane": {
            "label": "무토큰 고속 처리선",
            "intake_total_24h": led_total,
            "intake_zero_token_24h": led_zero,
            "zero_token_share_pct_24h": _pct(led_zero, led_total),
            "intake_skip_research_24h": led_skip,
            "intake_llm_needed_24h": led_llm,
            "router_ledger_all": led_all,
            "script_hit_calls_24h": hits_calls,
            "script_hit_matched_24h": hits_hit,
            "script_hit_pct_24h": _pct(hits_hit, hits_calls),
            "script_hits_all": hits_all,
            "consume_total": cons_total,
            "consume_24h": cons_24,
            "runner_lines_24h": run_lines,
            "runner_jobs_ok_24h": run_ok,
            "runner_jobs_fail_24h": run_fail,
            "runner_last_run": (dt.datetime.fromtimestamp(last_run, KST).isoformat(timespec="seconds")
                                if last_run else None),
        },
        # ── 2. 완료 전용 출구 ───────────────────────────────────────
        "2_fast_close_exit": {},
        # ── 3. 선점 잠금 ──────────────────────────────────────────
        "3_claim_lock": {},
        # ── 4. 실시간 배분 ─────────────────────────────────────────
        "4_realtime_dispatch": {},
        # ── 5. 성공 패턴 자동 재사용 ─────────────────────────────────
        "5_success_reuse": {},
    }

    fce_path = os.path.join(state, "fast_close_exit_index.json")
    fce = _load_json(fce_path) if os.path.isfile(fce_path) else None
    fce_tickets = fce_receipts = 0
    fce_updated = None
    if isinstance(fce, dict):
        ent = fce.get("entries")
        if isinstance(ent, list):
            fce_receipts = len(ent)
        elif isinstance(ent, dict):
            fce_receipts = len(ent)
        bt = fce.get("by_ticket")
        if isinstance(bt, dict):
            fce_tickets = len(bt)
        else:
            fce_tickets = fce_receipts
        fce_updated = fce.get("updated_at")
    out["items"]["2_fast_close_exit"] = {
        "label": "완료 전용 출구(fast_close_exit)",
        "index_exists": bool(fce),
        "indexed_receipts": fce_receipts,
        "indexed_tickets": fce_tickets,
        "index_updated_at": fce_updated,
    }

    # ── 3. board.lock 대기·보유 ────────────────────────────────────
    bl_path = os.path.join(state, "board_lock_events.jsonl")
    waits, holds, waits_claim = [], [], []
    busy = over10 = 0
    bl_n = 0
    for r in _iter_jsonl(bl_path):
        bl_n += 1
        ts = _iso_ts_to_epoch(r.get("ts"))
        if ts is None or ts < lo:
            continue
        act = r.get("action")
        if act == "acquired_after_wait":
            try:
                w = int(r.get("wait_ms") or 0)
            except Exception:
                w = 0
            waits.append(w)
            if w > 10000:
                over10 += 1
            if str(r.get("cmd") or "") == "claim":
                waits_claim.append(w)
        elif act == "released":
            try:
                h = int(r.get("hold_ms") or 0)
            except Exception:
                h = 0
            holds.append(h)
        elif act == "board_busy":
            busy += 1
    waits.sort()
    holds.sort()
    waits_claim.sort()
    out["items"]["3_claim_lock"] = {
        "label": "선점 잠금(잠금 밖 판단·안에서 발급만)",
        "events_all": bl_n,
        "waited_24h": len(waits),
        "wait_ms_median_24h": _pctile(waits, 0.5),
        "wait_ms_p95_24h": _pctile(waits, 0.95),
        "wait_ms_max_24h": (waits[-1] if waits else 0),
        "wait_over10s_24h": over10,
        "claim_waited_24h": len(waits_claim),
        "claim_wait_ms_p95_24h": _pctile(waits_claim, 0.95),
        "released_24h": len(holds),
        "hold_ms_median_24h": _pctile(holds, 0.5),
        "hold_ms_p95_24h": _pctile(holds, 0.95),
        "board_busy_24h": busy,
    }

    # ── 4. 실시간 배분(유령 0 · 레인 상한 · 완료량) ─────────────────
    gh_path = os.path.join(state, "ghost_claim_guard.json")
    gh = _load_json(gh_path) if os.path.isfile(gh_path) else None
    ls_path = os.path.join(state, "load_state.json")
    ls = _load_json(ls_path) if os.path.isfile(ls_path) else None
    sc_path = os.path.join(state, "autonomy_7day_scorecard.json")
    sc = _load_json(sc_path) if os.path.isfile(sc_path) else None
    done_24h = None
    strict_pass_pct = None
    if isinstance(sc, dict):
        m = sc.get("metrics") or {}
        comp = m.get("compounding") or {}
        cons = m.get("consistency") or {}
        done_24h = comp.get("done_24h")
        strict_pass_pct = cons.get("strict_pass_pct")
    out["items"]["4_realtime_dispatch"] = {
        "label": "실시간 배분(실행 확인 임대만 유지 · 빈 일꾼 경량 전환)",
        "ghost_guard_enabled": bool(gh.get("enabled")) if isinstance(gh, dict) else False,
        "ghost_guard_scanned": (gh.get("scanned") if isinstance(gh, dict) else None),
        "ghost_count": (gh.get("ghost_count") if isinstance(gh, dict) else None),
        "ghost_guard_ts": (gh.get("ts") if isinstance(gh, dict) else None),
        "load_band": (ls.get("band") if isinstance(ls, dict) else None),
        "load_max_lanes": (ls.get("max_lanes") if isinstance(ls, dict) else None),
        "load_blocked": (ls.get("blocked") if isinstance(ls, dict) else None),
        "done_24h": done_24h,
        "strict_pass_pct": strict_pass_pct,
    }

    # ── 5. 성공 패턴 자동 재사용 ──────────────────────────────────
    pp_path = os.path.join(state, "prepass_pack_log.jsonl")
    pp_total = pp_saved_24 = pp_misfire_24 = pp_24 = 0
    for r in _iter_jsonl(pp_path):
        pp_total += 1
        ts = _iso_ts_to_epoch(r.get("ts"))
        if ts is None or ts < lo:
            continue
        pp_24 += 1
        if r.get("slot_saved"):
            pp_saved_24 += 1
        try:
            if int(r.get("misfire") or 0) > 0:
                pp_misfire_24 += 1
        except Exception:
            pass

    rs_path = os.path.join(state, "support_recipe_stats.json")
    rs = _load_json(rs_path) if os.path.isfile(rs_path) else None
    rec_total_usage = rec_used = rec_count = 0
    if isinstance(rs, dict) and isinstance(rs.get("recipes"), dict):
        rc = rs["recipes"]
        rec_count = len(rc)
        for _k, v in rc.items():
            if not isinstance(v, dict):
                continue
            try:
                u = int(v.get("usage_count") or 0)
            except Exception:
                u = 0
            rec_total_usage += u
            if u > 0:
                rec_used += 1

    sp_path = os.path.join(state, "success_patterns.json")
    sp = _load_json(sp_path) if os.path.isfile(sp_path) else None
    sp_info = {"exists": bool(sp)}
    if isinstance(sp, dict):
        sp_info.update({
            "generated_at": sp.get("generated_at"),
            "total_receipts": (sp.get("counts") or {}).get("total"),
            "success_rate": (sp.get("counts") or {}).get("success_rate"),
            "top_conditions": len(sp.get("top_conditions") or []),
        })
    out["items"]["5_success_reuse"] = {
        "label": "성공 패턴 자동 재사용(레시피·영수증·교훈)",
        "prepass_total": pp_total,
        "prepass_24h": pp_24,
        "prepass_slot_saved_24h": pp_saved_24,
        "prepass_misfire_24h": pp_misfire_24,
        "recipe_count": rec_count,
        "recipe_used_kinds": rec_used,
        "recipe_usage_total": rec_total_usage,
        "router_reused_24h": led_reused,
        "router_stale_24h": led_stale,
        "success_patterns": sp_info,
    }

    # ── 1차 목표 요약 ─────────────────────────────────────────────
    goals = {
        "intake_total_24h": led_total,
        "intake_zero_token_24h": led_zero,
        "zero_token_share_pct_24h": _pct(led_zero, led_total),
        "prepass_slot_saved_24h": pp_saved_24,
        "recipe_usage_total": rec_total_usage,
        "fast_close_indexed_receipts": fce_receipts,
        "claim_wait_ms_p95_24h": _pctile(waits, 0.95),
        "claim_wait_over10s_24h": over10,
        "ghost_count": out["items"]["4_realtime_dispatch"]["ghost_count"],
        "router_reused_24h": led_reused,
    }
    out["goals"] = goals
    out["one_line"] = (
        "무토큰 처리율 {z}% ({zz}/{nn}) · 레시피 절감 {s}건/24h · 잠금대기 p95 {p}ms(10초초과 {o}) · "
        "유령임대 {g} · 재사용 REUSED {r}"
    ).format(z=goals["zero_token_share_pct_24h"], zz=led_zero, nn=led_total,
             s=pp_saved_24, p=goals["claim_wait_ms_p95_24h"], o=over10,
             g=goals["ghost_count"], r=led_reused)
    return out


def write_out(res, out_path, jsonl_path=None):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp = out_path + ".tmp.%d" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, out_path)
    if jsonl_path:
        try:
            with open(jsonl_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": res["generated_at"], "window_hours": res["window_hours"],
                                     "goals": res["goals"], "one_line": res["one_line"]},
                                    ensure_ascii=False) + "\n")
        except OSError as _silent_e:
            print("[silent-io] scripts/boost10x_baseline.py:407 %r" % (_silent_e,), file=sys.stderr)


def selftest():
    """임시 폴더의 합성 기록으로 계산 8케이스를 검증한다(실 state 무변경)."""
    ok = True

    def ck(name, cond):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + name)
        if not cond:
            ok = False

    with tempfile.TemporaryDirectory(prefix="boost10x_selftest_") as td:
        home = os.path.join(td, "hermes")
        for sub in ("state", "scripts", "logs"):
            os.makedirs(os.path.join(home, sub), exist_ok=True)
        now = 1798500000.0
        # router5 ledger: 4건 중 2건 zero_token (24h), 1건은 24h 밖
        with open(os.path.join(home, "state", "router5_ledger.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": now - 100, "zero_token": True, "skip_research": True, "research_status": "REUSED", "llm_proxy_needed": False}) + "\n")
            fh.write(json.dumps({"ts": now - 200, "zero_token": True, "skip_research": False, "research_status": "STALE", "llm_proxy_needed": False}) + "\n")
            fh.write(json.dumps({"ts": now - 300, "zero_token": False, "skip_research": False, "research_status": "MISS", "llm_proxy_needed": True}) + "\n")
            fh.write(json.dumps({"ts": now - 300, "zero_token": False, "skip_research": False, "research_status": "MISS", "llm_proxy_needed": True}) + "\n")
            fh.write(json.dumps({"ts": now - 90000, "zero_token": True, "skip_research": True, "research_status": "REUSED"}) + "\n")
        # zero_script_hits: 3건 24h, 1건 매칭
        with open(os.path.join(home, "scripts", "zero_script_hits.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": now - 10, "count": 1}) + "\n")
            fh.write(json.dumps({"ts": now - 20, "count": 0}) + "\n")
            fh.write(json.dumps({"ts": now - 30, "count": 0}) + "\n")
        # consume: 2건 24h
        with open(os.path.join(home, "state", "zero_router_consume.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": now - 10, "script": "queue_auto_triage.py", "mode": "consumed", "rc": 0}) + "\n")
            fh.write(json.dumps({"ts": now - 20, "script": "load_gate.py", "mode": "consumed", "rc": 0}) + "\n")
            fh.write(json.dumps({"ts": now - 99999, "script": "load_gate.py", "mode": "consumed", "rc": 0}) + "\n")
        # board lock: 대기 3건(중 1건 10초 초과), 보유 2건
        with open(os.path.join(home, "state", "board_lock_events.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": dt.datetime.fromtimestamp(now - 50, KST).isoformat(timespec="seconds"), "cmd": "claim", "action": "acquired_after_wait", "wait_ms": 1500}) + "\n")
            fh.write(json.dumps({"ts": dt.datetime.fromtimestamp(now - 60, KST).isoformat(timespec="seconds"), "cmd": "claim", "action": "acquired_after_wait", "wait_ms": 12000}) + "\n")
            fh.write(json.dumps({"ts": dt.datetime.fromtimestamp(now - 70, KST).isoformat(timespec="seconds"), "cmd": "touch", "action": "acquired_after_wait", "wait_ms": 800}) + "\n")
            fh.write(json.dumps({"ts": dt.datetime.fromtimestamp(now - 80, KST).isoformat(timespec="seconds"), "cmd": "release", "action": "released", "hold_ms": 2200}) + "\n")
            fh.write(json.dumps({"ts": dt.datetime.fromtimestamp(now - 90, KST).isoformat(timespec="seconds"), "cmd": "release", "action": "released", "hold_ms": 900}) + "\n")
        # prepass: 2건 24h 중 1건 slot_saved
        with open(os.path.join(home, "state", "prepass_pack_log.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": dt.datetime.fromtimestamp(now - 50, KST).isoformat(), "slot_saved": True, "misfire": 0}) + "\n")
            fh.write(json.dumps({"ts": dt.datetime.fromtimestamp(now - 60, KST).isoformat(), "slot_saved": False, "misfire": 1}) + "\n")
        # recipes
        with open(os.path.join(home, "state", "support_recipe_stats.json"), "w", encoding="utf-8") as fh:
            json.dump({"recipes": {"R001": {"usage_count": 10}, "R002": {"usage_count": 0}}}, fh)
        # ghost / load / scorecard / fast close index
        json.dump({"enabled": True, "scanned": 3, "ghost_count": 0, "ts": "x"}, open(os.path.join(home, "state", "ghost_claim_guard.json"), "w"))
        json.dump({"band": "NORMAL", "max_lanes": 6, "blocked": False}, open(os.path.join(home, "state", "load_state.json"), "w"))
        json.dump({"metrics": {"compounding": {"done_24h": 7}, "consistency": {"strict_pass_pct": 98.7}}}, open(os.path.join(home, "state", "autonomy_7day_scorecard.json"), "w"))
        json.dump({"entries": [1, 2, 3], "by_ticket": {"a": 1, "b": 2}, "updated_at": "x"}, open(os.path.join(home, "state", "fast_close_exit_index.json"), "w"))
        # runner log
        with open(os.path.join(home, "logs", "hermes_zero_token_runner.log"), "w", encoding="utf-8") as fh:
            ts = dt.datetime.fromtimestamp(now - 30, KST).strftime("%Y-%m-%d %H:%M:%S")
            fh.write(ts + " A:성공(x) B:실패1 C:성공(y)\n")

        r = collect(hermes_home=home, window_hours=24, now=now)
        i1 = r["items"]["1_zero_token_lane"]
        i3 = r["items"]["3_claim_lock"]
        i5 = r["items"]["5_success_reuse"]
        ck("ledger 24h count=4", i1["intake_total_24h"] == 4)
        ck("zero_token 24h=2 · 50.0%", i1["intake_zero_token_24h"] == 2 and i1["zero_token_share_pct_24h"] == 50.0)
        ck("script hit 1/3", i1["script_hit_matched_24h"] == 1 and i1["script_hit_calls_24h"] == 3)
        ck("consume 24h=2 total=3", i1["consume_24h"] == 2 and i1["consume_total"] == 3)
        ck("runner ok=2 fail=1", i1["runner_jobs_ok_24h"] == 2 and i1["runner_jobs_fail_24h"] == 1)
        ck("lock waited=3 over10s=1 p95=12000", i3["waited_24h"] == 3 and i3["wait_over10s_24h"] == 1 and i3["wait_ms_p95_24h"] == 12000)
        ck("lock hold n=2 med=2200", i3["released_24h"] == 2 and i3["hold_ms_median_24h"] == 2200)
        ck("prepass saved=1 misfire=1", i5["prepass_slot_saved_24h"] == 1 and i5["prepass_misfire_24h"] == 1)
        ck("recipes usage=10 used=1", i5["recipe_usage_total"] == 10 and i5["recipe_used_kinds"] == 1)
        ck("ghost 0 done_24h 7", r["items"]["4_realtime_dispatch"]["ghost_count"] == 0 and r["goals"]["intake_zero_token_24h"] == 2)
        ck("fast close index 3/2", r["items"]["2_fast_close_exit"]["indexed_receipts"] == 3 and r["items"]["2_fast_close_exit"]["indexed_tickets"] == 2)
        # write & rollback
        outp = os.path.join(home, "state", "boost10x_baseline.json")
        write_out(r, outp, outp.replace(".json", ".jsonl"))
        ck("write_out creates json", os.path.isfile(outp) and os.path.isfile(outp.replace(".json", ".jsonl")))
        os.environ[ROLLBACK_ENV] = "0"
        try:
            ck("rollback flag off", _flag_on() is False)
        finally:
            os.environ.pop(ROLLBACK_ENV, None)
    print("SELFTEST %s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="261228-BOOST10X1 10배 부스트 기준선 측정기 (0원·읽기 전용)")
    ap.add_argument("--window-hours", type=float, default=24.0)
    ap.add_argument("--json", action="store_true", help="결과 JSON 전체를 표준출력으로")
    ap.add_argument("--dry-run", action="store_true", help="state 파일에 쓰지 않고 출력만")
    ap.add_argument("--out", default=None, help="결과 JSON 경로(기본 ~/.hermes/state/boost10x_baseline.json)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()
    if not _flag_on():
        print(json.dumps({"schema": SCHEMA, "skipped": True, "reason": ROLLBACK_ENV + "=0"}, ensure_ascii=False))
        return 0
    res = collect(window_hours=a.window_hours)
    out_path = a.out or os.path.join(DEFAULT_HERMES, "state", "boost10x_baseline.json")
    if not a.dry_run:
        write_out(res, out_path, out_path.replace(".json", ".jsonl"))
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        print("[BOOST10X 기준선] " + res["one_line"])
        print("  저장: " + ("(dry-run)" if a.dry_run else out_path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
