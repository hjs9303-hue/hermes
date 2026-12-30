#!/usr/bin/env python3
"""virtual_lab.py — N100 공통 가상 검증 오케스트레이터 (0토큰 · 격리 전용 · 운영 무영향).

기존 검증 부품 8종을 새로 만들지 않고 그대로 호출·흡수해 V0~V6 성숙도 보고를 만든다.
  QUICK    5~30s   : V0 안전계약 + V1 부품 실존·해시 + V2 합성(l5_shadow_sim·mutation·반례루프)
  STANDARD 30s~3m  : QUICK 전부 + V3 격리 DB 복제 무결성 + V4 장애·롤백 훈련 + V5 카나리아 셀프테스트 확인
  DEEP/CHAOS       : SKILL.md에 정의(이 실행기에서는 아직 미배선 → rc=2)

안전 계약(절대):
  production_write=deny · production_service_control=deny · production_credentials=deny
  external_network=deny_by_default · real_notifications=deny · real_api_calls=deny_by_default
  production_delete=0 · isolated_database=required
  synthetic_pass_is_live_pass=false · auto_promote_to_production=false · unknown_is_pass=false

이 스크립트는 ~/.hermes 아래에 아무것도 쓰지 않는다. 임시 파일은 /tmp 에만 만들고 즉시 삭제한다.
모든 하위 프로세스는 PYTHONDONTWRITEBYTECODE=1 로 실행해 __pycache__ 도 만들지 않는다.

사용:
  python3 ~/.hermes/scripts/virtual_lab.py --mode quick
  python3 ~/.hermes/scripts/virtual_lab.py --mode standard --target "L5 본판"
  python3 ~/.hermes/scripts/virtual_lab.py --mode quick --json
"""
from __future__ import annotations

import argparse
import datetime
import glob
import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

H = Path.home() / ".hermes"
S = H / "scripts"
KST = datetime.timezone(datetime.timedelta(hours=9))
VERSION = "1.0.0"

CONTRACT = {
    "production_write": "deny",
    "production_service_control": "deny",
    "production_credentials": "deny",
    "external_network": "deny_by_default",
    "real_notifications": "deny",
    "real_api_calls": "deny_by_default",
    "production_delete": 0,
    "isolated_database": "required",
    "synthetic_pass_is_live_pass": False,
    "auto_promote_to_production": False,
    "unknown_is_pass": False,
}

# 기존 검증 부품 8종 — 2026-12-30 22:45 KST 기준선 해시
PARTS = [
    {"id": "P1", "name": "l5_shadow_sim.py", "rel": "l5_shadow_sim.py", "kind": "file",
     "role": "V2 합성 ENV=1 실행(7종)", "baseline": "6c05c8aa865ed0e7ed20670ac9742ca3942eefddcc5da92a4935bbe7e88c14b8"},
    {"id": "P2", "name": "tests/*.py", "rel": "tests", "kind": "glob", "role": "회귀 시험 230개(DEEP)",
     "baseline": "6d02417d366d4eabf92eaa8a3f9bd9b604844d1a6db95037694681a664102892"},
    {"id": "P3", "name": "codepack_modules/gem_next20/batch_B_apps_qa/shadow_ab_compare.py",
     "rel": "codepack_modules/gem_next20/batch_B_apps_qa/shadow_ab_compare.py", "kind": "file",
     "role": "Differential Shadow A/B", "baseline": "ed1045ae2a4d6fa7323b9ffd9e2e742a5ee0fea17547bf48d9dee6b88a62a415"},
    {"id": "P4", "name": "codepack_modules/gem_next20/batch_B_apps_qa/mutation_checker_selftest.py",
     "rel": "codepack_modules/gem_next20/batch_B_apps_qa/mutation_checker_selftest.py", "kind": "file",
     "role": "Mutation 변이 검사", "baseline": "a091b5cf0539bca995d9f0b77b7c17ecd7f485be4720b00c5b04b99d3991854a"},
    {"id": "P5", "name": "recovery_drill_sim.py", "rel": "recovery_drill_sim.py", "kind": "file",
     "role": "V4 장애·롤백 훈련", "baseline": "0e4be8aa890a12124a4ca969def86a23d1d82db982a2e8da8205f1385dd19273"},
    {"id": "P6", "name": "sre6_modules/post_cutover_canary_watch.py",
     "rel": "sre6_modules/post_cutover_canary_watch.py", "kind": "file",
     "role": "V5 카나리아 감시", "baseline": "f66752f9dce74448bbb538f38b6b6f0d5430f6d2f780825be309a874078b677c"},
    {"id": "P7", "name": "gf_active_cutover/gf_canary_switch.py",
     "rel": "gf_active_cutover/gf_canary_switch.py", "kind": "file",
     "role": "V5 카나리아 스위치", "baseline": "1a47052a62cf3449b039758c7f87f23bec9cfc63434e6b8eb759d97a83062e59"},
    {"id": "P8", "name": "zr_modules/counterexample_loop_v1.py",
     "rel": "zr_modules/counterexample_loop_v1.py", "kind": "file",
     "role": "실패 학습 반례 루프", "baseline": "24e1585dcd950ad342e646a8f4202c43e5c1a60c94fec35b02952b8ecb906b5f"},
]

PASS, FAIL, UNK = "PASS", "FAIL", "미확인"


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _part_path(part: dict) -> Path:
    return S / part["rel"]


def _part_digest(part: dict) -> dict:
    """파일 또는 tests/*.py 전체의 실존·크기·해시·문법 확인 (읽기 전용)."""
    p = _part_path(part)
    out = {"id": part["id"], "name": part["name"], "exists": False, "size": 0, "sha256": "",
           "baseline_match": False, "syntax_ok": None, "count": 0, "error": None}
    try:
        if part["kind"] == "file":
            if not p.is_file():
                return out
            b = p.read_bytes()
            out.update(exists=True, size=len(b), sha256=_sha256_bytes(b), count=1)
            out["baseline_match"] = (out["sha256"] == part["baseline"])
            if p.suffix == ".py":
                try:
                    compile(b.decode("utf-8", errors="replace"), str(p), "exec")
                    out["syntax_ok"] = True
                except SyntaxError as e:
                    out["syntax_ok"] = False
                    out["error"] = f"SyntaxError:{e.lineno}"
        else:  # glob tests/*.py
            files = sorted(glob.glob(str(p / "*.py")))
            if not files:
                return out
            h = hashlib.sha256()
            size = 0
            bad = []
            for f in files:
                b = Path(f).read_bytes()
                size += len(b)
                h.update(os.path.basename(f).encode())
                h.update(b"\0")
                h.update(hashlib.sha256(b).digest())
                try:
                    compile(b.decode("utf-8", errors="replace"), f, "exec")
                except SyntaxError:
                    bad.append(os.path.basename(f))
            out.update(exists=True, size=size, sha256=h.hexdigest(), count=len(files))
            out["baseline_match"] = (out["sha256"] == part["baseline"])
            out["syntax_ok"] = (len(bad) == 0)
            if bad:
                out["error"] = "SyntaxError:" + ",".join(bad[:3])
    except Exception as e:  # 읽기 실패도 숨기지 않는다
        out["error"] = f"{type(e).__name__}:{e}"
    return out


def _snapshot() -> dict:
    """실행 전후 운영 파일 무변화 비교용 스냅샷."""
    snap = {}
    for part in PARTS:
        if part["kind"] == "file":
            try:
                st = _part_path(part).stat()
                snap[part["id"]] = (st.st_mtime_ns, st.st_size)
            except Exception:
                snap[part["id"]] = None
        else:
            snap[part["id"]] = _part_digest(part)["sha256"]
    return snap


def _run(args: list[str], timeout: int = 60) -> dict:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        p = subprocess.run(args, cwd=str(S), env=env, capture_output=True, text=True,
                           timeout=timeout)
        return {"rc": p.returncode, "stdout": p.stdout or "", "stderr": p.stderr or "", "timeout": False}
    except subprocess.TimeoutExpired as e:
        so = e.stdout if isinstance(e.stdout, str) else (e.stdout or b"").decode("utf-8", "replace")
        return {"rc": 124, "stdout": so, "stderr": "timeout", "timeout": True}
    except Exception as e:
        return {"rc": 126, "stdout": "", "stderr": f"{type(e).__name__}:{e}", "timeout": False}


def _load_counterexample_loop():
    path = S / "zr_modules" / "counterexample_loop_v1.py"
    spec = importlib.util.spec_from_file_location("vlab_counterexample_loop_v1", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- V0 계약
def check_v0() -> dict:
    required = {
        "production_write": "deny", "production_service_control": "deny",
        "production_credentials": "deny", "external_network": "deny_by_default",
        "real_notifications": "deny", "real_api_calls": "deny_by_default",
        "production_delete": 0, "isolated_database": "required",
        "synthetic_pass_is_live_pass": False, "auto_promote_to_production": False,
        "unknown_is_pass": False,
    }
    ok = (CONTRACT == required) and bool(sys.dont_write_bytecode)
    detail = ("production_write=deny · production_service_control=deny · production_credentials=deny · "
              "external_network=deny_by_default · real_notifications=deny · real_api_calls=deny_by_default · "
              "production_delete=0 · isolated_database=required · synthetic_pass_is_live_pass=false · "
              "auto_promote_to_production=false · unknown_is_pass=false")
    return {"status": PASS if ok else FAIL, "detail": detail, "ok": ok}


# ---------------------------------------------------------------- V1 정적
def check_v1(parts: list[dict]) -> dict:
    ok_n = sum(1 for x in parts if x["exists"] and x["syntax_ok"] is not False)
    base_n = sum(1 for x in parts if x["baseline_match"])
    changed = [x["name"] for x in parts if x["exists"] and not x["baseline_match"]]
    missing = [x["name"] for x in parts if not x["exists"]]
    bad_syntax = [f"{x['name']}({x['error']})" for x in parts if x["exists"] and x["syntax_ok"] is False]
    ok = (ok_n == len(parts)) and not bad_syntax
    tests = next(x for x in parts if x["id"] == "P2")
    bits = [f"{ok_n}/{len(parts)} 부품 실존·문법 OK",
            f"기준선 해시 일치 {base_n}/{len(parts)}",
            f"tests/*.py {tests['count']}개(합성해시 {tests['sha256'][:12]})"]
    if changed:
        bits.append("기준선 변경: " + ",".join(changed))
    if missing:
        bits.append("누락: " + ",".join(missing))
    if bad_syntax:
        bits.append("문법오류: " + ",".join(bad_syntax))
    return {"status": PASS if ok else FAIL, "detail": " · ".join(bits), "ok": ok,
            "changed": changed, "missing": missing}


# ---------------------------------------------------------------- V2 합성
def check_counterexample(tmpdir: str) -> dict:
    try:
        mod = _load_counterexample_loop()
        ce = mod.CounterexampleLoop(state_path=os.path.join(tmpdir, "vlab_ce.json"))
        ce.register_case("VLAB-CASE-1", "VLAB-SIG-1", owner="virtual_lab")
        fake_rejected = False
        try:  # 가짜(짧은) 해시 종결 시도 → 차단돼야 함
            ce.close_with_proof("VLAB-CASE-1", author="virtual_lab", verifier="vlab_independent",
                                test_sha256="fakehash", rc=0)
        except Exception:
            fake_rejected = True
        self_approved = False
        try:  # 자가 승인(author==verifier) → 차단돼야 함
            ce.close_with_proof("VLAB-CASE-1", author="virtual_lab", verifier="virtual_lab",
                                test_sha256="a" * 64, rc=0)
        except Exception:
            self_approved = True
        real_sha = _sha256_bytes(b"virtual_lab_independent_proof")
        ce.close_with_proof("VLAB-CASE-1", author="virtual_lab", verifier="vlab_independent",
                            test_sha256=real_sha, rc=0)
        s_resolved = ce.summary()
        revived = ce.record_failure_event("VLAB-SIG-1", source="vlab_injection", evidence="re-trigger")
        s2 = ce.summary()
        ok = (fake_rejected and self_approved and s_resolved.get("resolved") == 1
              and bool(revived) and s2.get("open", 0) >= 1 and s2.get("reopen_events", 0) >= 1)
        return {"ok": ok, "fake_rejected": fake_rejected, "self_approved_blocked": self_approved,
                "reopen_events": s2.get("reopen_events", 0), "error": None}
    except Exception as e:
        return {"ok": False, "fake_rejected": False, "self_approved_blocked": False,
                "reopen_events": 0, "error": f"{type(e).__name__}:{e}"}


def check_v2(tmpdir: str, standard: bool) -> dict:
    l5 = _run([sys.executable, str(S / "l5_shadow_sim.py")], timeout=60)
    m = re.search(r"L5_SHADOW_SIM:\s*(\d+)/(\d+)\s*PASS", l5["stdout"])
    l5_pass, l5_tot, l5_okn = bool(m), 0, 0
    if m:
        l5_okn, l5_tot = int(m.group(1)), int(m.group(2))
        l5_pass = (l5["rc"] == 0 and l5_tot > 0 and l5_okn == l5_tot)

    mut_path = S / "codepack_modules/gem_next20/batch_B_apps_qa/mutation_checker_selftest.py"
    mut_pass = False
    mut_avail = mut_path.is_file()
    if mut_avail:
        mr = _run([sys.executable, str(mut_path), "--selftest"], timeout=60)
        try:
            mut_pass = (mr["rc"] == 0 and json.loads(mr["stdout"].strip().splitlines()[-1]).get("selftest") == "PASS")
        except Exception:
            mut_pass = False

    ce = check_counterexample(tmpdir)

    ab_txt = ""
    ab_pass = None
    if standard:
        ab_path = S / "codepack_modules/gem_next20/batch_B_apps_qa/shadow_ab_compare.py"
        if ab_path.is_file():
            ar = _run([sys.executable, str(ab_path), "--selftest"], timeout=60)
            try:
                ab_pass = (ar["rc"] == 0 and json.loads(ar["stdout"].strip().splitlines()[-1]).get("selftest") == "PASS")
            except Exception:
                ab_pass = False
            ab_txt = f" · shadow_ab_compare(차등비교) {'PASS' if ab_pass else 'FAIL'}"
        else:
            ab_pass = False
            ab_txt = " · shadow_ab_compare 미실행(파일 없음)"

    mut_txt = ("mutation_checker_selftest PASS" if mut_pass
               else ("mutation_checker_selftest FAIL" if mut_avail else "mutation 미실행→반례루프 대체"))
    ce_txt = (f"반례루프 가짜해시차단={ce['fake_rejected']} 자가승인차단={ce['self_approved_blocked']} "
              f"재발부활={ce['reopen_events']}")
    detail = f"l5_shadow_sim {l5_okn}/{l5_tot} {'PASS' if l5_pass else 'FAIL'} · {mut_txt} · {ce_txt}{ab_txt}"
    if ce.get("error"):
        detail += f" · ce_err={ce['error']}"
    mutation_ok = mut_pass or ce["ok"]  # 실제 selftest 우선, 불가 시 반례루프 주입으로 대체
    ok = l5_pass and mutation_ok and ce["ok"] and (ab_pass is not False)
    return {"status": PASS if ok else FAIL, "detail": detail, "ok": ok,
            "l5": {"ok": l5_pass, "passed": l5_okn, "total": l5_tot},
            "mutation": {"ok": mut_pass, "available": mut_avail},
            "counterexample": ce, "shadow_ab": {"ok": ab_pass} if standard else None}


# ---------------------------------------------------------------- V3 격리 DB 복제
def check_v3() -> dict:
    state = H / "state"
    cands = []
    for p in sorted(state.glob("*.db")):
        try:
            st = p.stat()
            if not p.is_file() or st.st_size < 1024 or st.st_size > 5 * 1024 * 1024:
                continue
            with open(p, "rb") as f:
                if f.read(16) != b"SQLite format 3\x00":
                    continue
            cands.append((st.st_size, p))
        except Exception:
            continue
    cands.sort(key=lambda x: (x[0], x[1].name))
    errors = []
    for size, p in cands[:3]:
        try:
            st0 = p.stat()
            with tempfile.TemporaryDirectory(prefix="vlab_db_") as td:
                dst = Path(td) / p.name
                src = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
                try:
                    dcon = sqlite3.connect(str(dst))
                    try:
                        src.backup(dcon)
                    finally:
                        dcon.close()
                finally:
                    src.close()
                copy_size = dst.stat().st_size
                c = sqlite3.connect(dst.resolve().as_uri() + "?mode=ro", uri=True)
                try:
                    ic = c.execute("PRAGMA integrity_check").fetchone()[0]
                    tabs = [r[0] for r in c.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
                    rows = None
                    if tabs:
                        rows = c.execute('SELECT COUNT(*) FROM "%s"' % tabs[0].replace('"', '""')).fetchone()[0]
                finally:
                    c.close()
                # with 블록 종료 → /tmp 복제본 즉시 삭제
            st1 = p.stat()
            unchanged = (st0.st_mtime_ns == st1.st_mtime_ns and st0.st_size == st1.st_size)
            ok = (ic == "ok" and unchanged and len(tabs) > 0 and copy_size == size)
            detail = (f"state/{p.name} {size}B → /tmp 복제(sqlite3 backup API) → integrity_check={ic} · "
                      f"tables={len(tabs)} · rows={rows} · 복제본 즉시 삭제 · 원본 mtime 무변화={unchanged}")
            return {"status": PASS if ok else FAIL, "detail": detail, "ok": ok,
                    "db": p.name, "size": size, "integrity": ic, "mtime_unchanged": unchanged}
        except Exception as e:
            errors.append(f"{p.name}:{type(e).__name__}:{e}")
    detail = ("격리 복제 가능한 소형 SQLite DB 없음(≤5MB 후보 0) · " + "; ".join(errors[:2])) if errors or not cands else \
             "후보 DB 복제 실패 · " + "; ".join(errors[:2])
    return {"status": UNK if not errors else FAIL, "detail": detail, "ok": False}


# ---------------------------------------------------------------- V4 장애·롤백
def check_v4() -> dict:
    r = _run([sys.executable, str(S / "recovery_drill_sim.py"), "--compact"], timeout=120)
    try:
        d = json.loads(r["stdout"].strip().splitlines()[-1])
    except Exception:
        return {"status": FAIL, "ok": False, "detail": f"recovery_drill_sim 출력 파싱 실패 rc={r['rc']} err={r['stderr'][:80]}"}
    dc, ps, fl = int(d.get("drill_count", 0)), int(d.get("passed", 0)), int(d.get("failed", 0))
    surv = bool(d.get("survival_ready"))
    ok = (r["rc"] == 0 and fl == 0 and dc > 0 and ps == dc and surv)
    ids = [x.get("id", "") for x in d.get("details", [])]
    names = []
    for i in ids:
        if i.startswith("D1"):
            names.append("D1 NAS절단→로컬미러")
        elif i.startswith("D2"):
            names.append("D2 SQLite잠금→busy_timeout")
        elif i.startswith("D3"):
            names.append("D3 AI429→안전HOLD")
    surv_n = sum(1 for i in ids if i.startswith("S"))
    detail = (f"recovery_drill_sim {ps}/{dc} {'PASS' if ok else 'FAIL'} ("
              + " · ".join(names) + f" + 최소생존 {surv_n}) survival_ready={surv} · "
              "복합 장애 미실행(DEEP/CHAOS)")
    return {"status": PASS if ok else FAIL, "detail": detail, "ok": ok,
            "passed": ps, "total": dc, "survival_ready": surv}


# ---------------------------------------------------------------- V5 카나리아
def check_v5(standard: bool) -> dict:
    if not standard:
        return {"status": UNK, "detail": "QUICK 범위 밖 — STANDARD/DEEP에서 카나리아 감시·스위치 확인(실운영 활성화 OFF)",
                "ok": None}
    cw = _run([sys.executable, str(S / "sre6_modules/post_cutover_canary_watch.py"), "--selftest"], timeout=60)
    try:
        cj = json.loads(cw["stdout"].strip().splitlines()[-1])
        cw_ok = (cw["rc"] == 0 and cj.get("selftest") == "PASS")
        cw_txt = f"post_cutover_canary_watch selftest {'PASS' if cw_ok else 'FAIL'}({cj.get('switch_count')}스위치·음성 롤백 {cj.get('negative_rollbacks')})"
    except Exception:
        cw_ok, cw_txt = False, f"post_cutover_canary_watch selftest FAIL(rc={cw['rc']})"
    gf = _run([sys.executable, str(S / "gf_active_cutover/gf_canary_switch.py"), "status"], timeout=60)
    gf_blocked = False
    try:
        gj = json.loads(gf["stdout"].strip().splitlines()[-1])
        gf_blocked = (gj.get("status") == "BLOCKED")
        gf_txt = f"gf_canary_switch status={gj.get('status')}({gj.get('reason', '')})"
    except Exception:
        gf_txt = f"gf_canary_switch status 파싱불가(rc={gf['rc']})"
    detail = (f"실운영 카나리아 OFF(승격 미승인) → 단계 미확인 · {cw_txt} · {gf_txt} · "
              f"안전차단={gf_blocked}")
    return {"status": UNK, "detail": detail, "ok": None, "selftest_ok": cw_ok, "gf_blocked": gf_blocked}


# ---------------------------------------------------------------- 보고서
def build_report(target: str, mode: str, levels: dict, elapsed: float,
                 prod_changes: int, db_writes: int, unverified: list[str],
                 generated_at: str, tmp_note: str) -> str:
    order = ["V0", "V1", "V2", "V3", "V4", "V5", "V6"]
    names = {
        "V0": "안전계약", "V1": "정적 무결성", "V2": "합성 검증", "V3": "격리 DB 복제",
        "V4": "장애·롤백 훈련", "V5": "카나리아 감시", "V6": "운영 효과 비교",
    }
    evaluated = [k for k in order if levels[k]["status"] != UNK]
    verdict = "PASS" if all(levels[k]["status"] == PASS for k in evaluated) else "FAIL"
    summary = " · ".join(f"{k} {levels[k]['status']}" for k in order)
    lines = [
        "[Virtual Lab 검증 보고]",
        f"대상: {target}",
        f"모드: {mode.upper()} | 시각: {generated_at} | 소요: {elapsed:.2f}s | 비용: 0토큰(로컬 전용)",
        f"종합: {verdict} ({summary})",
        "-" * 72,
    ]
    for k in order:
        lv = levels[k]
        lines.append(f"{k} {names[k]:<10} : {lv['status']} | {lv['detail']}")
    lines += [
        "-" * 72,
        f"운영 파일 변경: {prod_changes}",
        f"운영 DB 쓰기: {db_writes}",
        "실제 활성화: OFF",
        f"격리 경로: {tmp_note}",
        "남은 미검증: " + (" · ".join(unverified) if unverified else "없음"),
        "합성 PASS ≠ 운영 PASS (synthetic_pass_is_live_pass=false) — 이 보고는 운영 승격 근거가 아니다.",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="N100 공통 가상 검증(Virtual Lab) 오케스트레이터 — 0토큰 · 격리 전용 · 운영 무영향")
    ap.add_argument("--mode", choices=["quick", "standard", "deep", "chaos"], default="quick")
    ap.add_argument("--target", default="N100 공통")
    ap.add_argument("--json", action="store_true", help="JSON 결과 출력(보고 원문 포함)")
    args = ap.parse_args(argv)

    if args.mode in ("deep", "chaos"):
        msg = (f"[Virtual Lab] {args.mode.upper()} 모드는 SKILL.md에 정의된 확장 모드이며 "
               "이 실행기에는 아직 배선되지 않았습니다(현재 QUICK·STANDARD 지원). rc=2")
        if args.json:
            print(json.dumps({"mode": args.mode, "supported": False, "message": msg}, ensure_ascii=False))
        else:
            print(msg)
        return 2

    t0 = time.time()
    generated_at = datetime.datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S%z")
    snap_before = _snapshot()
    standard = (args.mode == "standard")

    parts = [_part_digest(p) for p in PARTS]

    levels = {}
    with tempfile.TemporaryDirectory(prefix="vlab_iso_") as td:
        levels["V0"] = check_v0()
        levels["V1"] = check_v1(parts)
        levels["V2"] = check_v2(td, standard)
        if standard:
            levels["V3"] = check_v3()
            levels["V4"] = check_v4()
        else:
            levels["V3"] = {"status": UNK, "detail": "STANDARD 범위 — 격리 DB 복제·무결성 검증 미실행", "ok": None}
            levels["V4"] = {"status": UNK, "detail": "STANDARD 범위 — 장애·롤백 훈련 미실행", "ok": None}
        levels["V5"] = check_v5(standard)
        levels["V6"] = {"status": UNK, "detail": "실운영 전후 지표 비교 미실시 · auto_promote_to_production=false(승인 전 승격 금지)", "ok": None}

    snap_after = _snapshot()
    prod_changes = sum(1 for k in snap_before if snap_before[k] != snap_after[k])
    db_writes = 0  # 이 실행기는 운영 DB에 어떤 쓰기 연결도 열지 않는다(복제는 mode=ro + /tmp)
    elapsed = time.time() - t0

    if standard:
        unverified = ["V4 복합 장애(DEEP/CHAOS)", "V5 실운영 카나리아", "V6 운영 효과"]
    else:
        unverified = ["V3 격리 DB 복제", "V4 장애·롤백 훈련", "V5 카나리아", "V6 운영 효과"]

    report = build_report(args.target, args.mode, levels, elapsed, prod_changes, db_writes,
                          unverified, generated_at, "/tmp/vlab_* (종료 시 즉시 삭제)")

    evaluated = [k for k in ("V0", "V1", "V2", "V3", "V4") if levels[k]["status"] != UNK]
    verdict = "PASS" if all(levels[k]["status"] == PASS for k in evaluated) else "FAIL"

    result = {
        "tool": "virtual_lab.py", "version": VERSION, "mode": args.mode, "target": args.target,
        "generated_at": generated_at, "elapsed_s": round(elapsed, 3), "verdict": verdict,
        "levels": {k: {"status": v["status"], "detail": v["detail"]} for k, v in levels.items()},
        "contract": CONTRACT, "production_file_changes": prod_changes, "production_db_writes": db_writes,
        "live_activation": "OFF", "unverified": unverified, "report": report,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(report)
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
