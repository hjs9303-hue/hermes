#!/usr/bin/env python3
"""wired_health_suite.py — 읽기 전용 핵심 건강검진 오케스트레이터 (WIRED_HEALTH_SUITE_V1).

목적 (2026-12-29 15:20 역엔트로피 급브레이크 반영 · 최소 실배선):
  만들어만 두고 외부 참조 0건이던 '핵심 읽기 전용 진단' 두 묶음만 실제 정기 호출로 연결한다.
    - sre6_modules : 사각지대 6종 체크 (SRE6_BLINDSPOTS_V1=1 로만 호출)
    - db4_modules  : SQLite·Redis·PostgreSQL·Meilisearch 읽기 전용 감사
  중복·불필요 자산은 이 스위트에 억지로 꽂지 않는다(분류표는 보고서 참고).

안전 원칙
  - 스위치: WIRED_HEALTH_SUITE_V1. 기본 "1"(켜짐), "0" = 롤백(아무것도 안 하고 종료).
  - 읽기 전용·dry-run 전용: --apply / --live 를 절대 넘기지 않는다.
  - OS nice 19: 호출 프로세스가 일반 우선순위여도 스스로 낮춘다(부하 무해).
  - flock 은 crontab 이 /tmp/wired_health_suite.lock 으로 건다.
  - 쓰기는 결과 요약 JSON 1개(~/.hermes/data/wired_health_latest.json)와
    크론탭 스냅샷 임시파일(/tmp)뿐. 기존 파일 삭제 0.

사용
  python3 ~/.hermes/scripts/wired_health_suite.py            # 전체 실행(약 90초)
  WIRED_HEALTH_SUITE_V1=0 python3 ~/.hermes/scripts/wired_health_suite.py   # 롤백(무동작)
  python3 ~/.hermes/scripts/wired_health_suite.py --summary   # 마지막 결과 요약만 출력
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ENV_FLAG = "WIRED_HEALTH_SUITE_V1"
HOME = Path.home() / ".hermes"
SCRIPTS = HOME / "scripts"
DATA = HOME / "data"
OUT = DATA / "wired_health_latest.json"
KST = timezone(timedelta(hours=9))


def enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1").strip() != "0"


def now_kst() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _parse_json_out(stdout: str):
    """모듈 stdout 에서 JSON 하나를 꺼낸다(앞뒤 공백·잡음 허용)."""
    s = stdout.strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except Exception:
        pass
    # 여러 줄 JSON 또는 마지막 JSON 줄 시도
    lines = [ln for ln in s.splitlines() if ln.strip().startswith(("{", "["))]
    for ln in reversed(lines):
        try:
            return json.loads(ln)
        except Exception:
            continue
    return None


def run_module(group: str, module_rel: str, args: list[str], mode: str, timeout: int,
               env_extra: dict | None = None, summarize=None) -> dict:
    path = SCRIPTS / module_rel
    rec = {"group": group, "module": module_rel, "mode": mode, "args": args,
           "rc": None, "ms": 0, "ok": False, "summary": None, "error": None}
    if not path.is_file():
        rec["error"] = "MODULE_MISSING"
        return rec
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    t0 = time.perf_counter()
    try:
        p = subprocess.run([sys.executable, str(path), *args], capture_output=True,
                           text=True, timeout=timeout, env=env, cwd=str(SCRIPTS))
        rec["rc"] = p.returncode
        out = p.stdout or ""
        err = (p.stderr or "").strip()
    except subprocess.TimeoutExpired:
        rec["ms"] = round((time.perf_counter() - t0) * 1000)
        rec["error"] = "TIMEOUT_%ss" % timeout
        return rec
    except Exception as e:  # noqa: BLE001
        rec["ms"] = round((time.perf_counter() - t0) * 1000)
        rec["error"] = type(e).__name__
        return rec
    rec["ms"] = round((time.perf_counter() - t0) * 1000)
    doc = _parse_json_out(out)
    try:
        rec["summary"] = summarize(doc, out, p.returncode, err) if summarize else (
            doc if isinstance(doc, dict) and len(json.dumps(doc)) < 1200 else {"text_head": out[:200]})
    except Exception as e:  # noqa: BLE001
        rec["summary"] = {"parse_error": type(e).__name__}
    if rec["error"] is None and err:
        rec["stderr_head"] = err[:200]
    return rec


# --------------------------------------------------------------------------- #
# 요약 파서 (각 모듈 출력 -> 작은 dict)
# --------------------------------------------------------------------------- #
def sum_selftest(doc, out, rc, err):
    text = (out or "").strip()
    if isinstance(doc, dict) and doc.get("selftest") is not None:
        ok = (rc == 0 and str(doc.get("selftest")).upper() == "PASS")
        return {"selftest": "PASS" if ok else "FAIL",
                "detail": {k: v for k, v in doc.items() if k != "selftest"}}
    # 비-JSON 자체시험 출력("PASS: ..." / "SELFTEST 9/9 PASS")
    ok = rc == 0 and ("PASS" in text.upper()) and ("FAIL" not in text.upper())
    return {"selftest": "PASS" if ok else "FAIL", "text_head": text[:160]}


def sum_dr(doc, out, rc, err):
    d = doc if isinstance(doc, dict) else {}
    results = d.get("results") or []
    return {"status": d.get("status"), "checked_count": d.get("checked_count"),
            "all_ok": all(r.get("ok") for r in results) if results else None,
            "files": [r.get("file") for r in results][:5]}


def sum_cron(doc, out, rc, err):
    d = doc if isinstance(doc, dict) else {}
    return {"status": d.get("status"), "job_count": d.get("job_count"),
            "hotspots": len(d.get("hotspots") or []),
            "failing_jobs": len(d.get("failing_jobs") or []),
            "jitter_recommendations": len(d.get("jitter_recommendations") or [])}


def sum_sqlite(doc, out, rc, err):
    d = doc if isinstance(doc, dict) else {}
    return {"read_only": d.get("read_only"), "count": d.get("count"),
            "count_real_files": d.get("count_real_files"),
            "total_bytes": d.get("total_bytes"), "wal_true": d.get("wal_true"),
            "wal_false": d.get("wal_false"),
            "wal_false_large": len(d.get("wal_false_large") or []),
            "exact_duplicates": len(d.get("exact_duplicates") or []),
            "empty_zero_byte": len(d.get("empty_zero_byte") or []),
            # 261230 DATA_CORE_3AXIS_V1: sqlite_audit_29 의 오래된·무점유 정본(생산자 은퇴 의심) 경고를 요약에 통과
            "stale_candidates": len(d.get("stale_candidates") or []),
            "stale_names": [c.get("rel") for c in (d.get("stale_candidates") or [])][:5]}


def sum_redis(doc, out, rc, err):
    d = doc if isinstance(doc, dict) else {}
    return {"backend": d.get("backend"), "redis": d.get("redis"), "degraded": d.get("degraded")}


def sum_pgmeili(doc, out, rc, err):
    d = doc if isinstance(doc, dict) else {}
    pg = d.get("pg") or {}
    meili = d.get("meili") or {}
    return {"read_only": d.get("read_only"), "guard_enabled": d.get("guard_enabled"),
            "pg_ok": pg.get("ok"), "pg_flags": (pg.get("flags") or [])[:6],
            "meili_ok": meili.get("ok"), "meili_flag_count": len(meili.get("flags") or []),
            "meili_indexes": len(meili.get("indexes") or {})}


# --------------------------------------------------------------------------- #
# 실제 실행 계획 (최소 실배선: sre6 + db4 만)
# --------------------------------------------------------------------------- #
def build_crontab_snapshot() -> Path:
    """현재 crontab 에서 이 모듈이 파싱 못 하는 @reboot/@special 줄만 빼고 스냅샷 저장."""
    raw = ""
    try:
        raw = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        raw = ""
    keep = []
    dropped = 0
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("@"):
            dropped += 1
            continue
        keep.append(line)
    tmp = Path("/tmp") / ("wired_health_crontab_%d.txt" % os.getpid())
    tmp.write_text("\n".join(keep) + "\n", encoding="utf-8")
    return tmp


def pick_dr_backup() -> Path | None:
    """실제 백업 SQLite 하나(읽기 전용 DR 복원 드릴 대상)를 고른다."""
    cands = sorted((HOME / "backups").glob("hq_queue_db_*/queue.db"))
    for c in reversed(cands):
        try:
            if c.is_file() and 1024 < c.stat().st_size < 20 * 1024 * 1024:
                return c
        except OSError:
            continue
    return None


def run_all() -> dict:
    t0 = time.perf_counter()
    checks: list[dict] = []

    # ---- sre6_modules (사각지대 6종, 스위치 SRE6_BLINDSPOTS_V1=1 로만 호출) ----
    sre_env = {"SRE6_BLINDSPOTS_V1": "1"}

    # 1) dr_restore_drill: 실제 백업 SQLite 1개 복원 드릴(+자체시험)
    backup = pick_dr_backup()
    if backup is not None:
        r = run_module("sre6_modules", "sre6_modules/dr_restore_drill.py", [str(backup)],
                       "real", 60, sre_env, sum_dr)
        r["ok"] = (r["rc"] == 0 and (r["summary"] or {}).get("status") == "DR_PASS"
                   and bool((r["summary"] or {}).get("all_ok")))
        checks.append(r)
    else:
        checks.append({"group": "sre6_modules", "module": "sre6_modules/dr_restore_drill.py",
                       "mode": "real", "ok": False, "rc": None, "ms": 0,
                       "error": "NO_BACKUP_FILE_FOUND"})
    r = run_module("sre6_modules", "sre6_modules/dr_restore_drill.py", ["--selftest"],
                   "selftest", 30, sre_env, sum_selftest)
    r["ok"] = r["rc"] == 0
    checks.append(r)

    # 2) cron_collision_and_cpu_smoother: 실제 crontab 스냅샷(특수 @줄 제외) 분석(+자체시험)
    snap = build_crontab_snapshot()
    try:
        r = run_module("sre6_modules", "sre6_modules/cron_collision_and_cpu_smoother.py",
                       ["--input", str(snap)], "real", 30, sre_env, sum_cron)
        st = (r["summary"] or {}).get("status")
        # rc=1 은 모듈 정지가 아니라 '같은 분 충돌(hotspot) 있음' 권고(ACTION_REQUIRED)다.
        r["ok"] = bool(r["rc"] in (0, 1) and st in ("OK", "ACTION_REQUIRED"))
        r["warn"] = (st == "ACTION_REQUIRED")
        checks.append(r)
    finally:
        try:
            snap.unlink()  # 이 실행이 방금 만든 /tmp 임시파일만 정리
        except OSError:
            pass
    r = run_module("sre6_modules", "sre6_modules/cron_collision_and_cpu_smoother.py",
                   ["--selftest"], "selftest", 30, sre_env, sum_selftest)
    r["ok"] = r["rc"] == 0
    checks.append(r)

    # 3~6) 나머지 사각지대 4종: 자체시험(입력 계약이 외부 비밀/정책 파일을 요구해 실데이터 없음)
    for mod in ("credential_health_probe.py", "approval_inbox_triage.py",
                "content_public_boundary_fixer.py", "post_cutover_canary_watch.py"):
        r = run_module("sre6_modules", "sre6_modules/" + mod, ["--selftest"],
                       "selftest", 30, sre_env, sum_selftest)
        r["ok"] = r["rc"] == 0
        checks.append(r)

    # ---- db4_modules (읽기 전용 실측 감사) ----
    r = run_module("db4_modules", "db4_modules/sqlite_audit_29.py", ["--json"],
                   "real", 200, None, sum_sqlite)
    r["ok"] = bool(r["rc"] == 0 and (r["summary"] or {}).get("read_only") is True)
    checks.append(r)

    r = run_module("db4_modules", "db4_modules/redis_4pattern.py", ["--ping"],
                   "real", 30, None, sum_redis)
    r["ok"] = bool(r["rc"] == 0 and (r["summary"] or {}).get("redis") is True)
    checks.append(r)

    r = run_module("db4_modules", "db4_modules/pg_meili_guard.py", ["--audit", "--json"],
                   "real", 90, None, sum_pgmeili)
    r["ok"] = bool(r["rc"] == 0 and (r["summary"] or {}).get("pg_ok") is True
                   and (r["summary"] or {}).get("meili_ok") is True)
    checks.append(r)

    # 자체시험 3종(코드 회귀 확인)
    for mod in ("sqlite_audit_29.py", "redis_4pattern.py", "pg_meili_guard.py"):
        r = run_module("db4_modules", "db4_modules/" + mod, ["--selftest"],
                       "selftest", 30, None, sum_selftest)
        r["ok"] = r["rc"] == 0
        checks.append(r)

    failed = [c for c in checks if not c.get("ok")]
    warned = [c for c in checks if c.get("warn")]
    doc = {
        "schema": "wired_health_v1",
        "switch": ENV_FLAG,
        "generated_at": now_kst(),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000),
        "read_only": True,
        "status": "OK" if not failed else "WARN",
        "checks_total": len(checks),
        "checks_ok": len(checks) - len(failed),
        "checks_failed": len(failed),
        "checks_warn": len(warned),
        "failed": [{"module": c["module"], "mode": c.get("mode"),
                    "rc": c.get("rc"), "error": c.get("error")} for c in failed],
        "warnings": [{"module": c["module"], "mode": c.get("mode"),
                      "detail": c.get("summary")} for c in warned],
        "groups": sorted({c["group"] for c in checks}),
        "checks": checks,
    }
    return doc


def write_latest(doc: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_name(OUT.name + ".tmp.%d" % os.getpid())
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OUT)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="읽기 전용 핵심 건강검진 (최소 실배선)")
    ap.add_argument("--summary", action="store_true", help="마지막 결과 요약만 출력")
    args = ap.parse_args(argv)

    if args.summary:
        if OUT.is_file():
            d = json.loads(OUT.read_text(encoding="utf-8"))
            print(json.dumps({k: d.get(k) for k in
                              ("status", "generated_at", "checks_total", "checks_ok",
                               "checks_failed", "checks_warn", "elapsed_ms", "groups")}, ensure_ascii=False))
            return 0
        print(json.dumps({"status": "NO_RESULT_YET"}))
        return 0

    if not enabled():
        print(json.dumps({"status": "DISABLED", "switch": ENV_FLAG, "read_only": True},
                         ensure_ascii=False))
        return 0

    try:
        os.nice(19)
    except (OSError, AttributeError):
        pass

    doc = run_all()
    write_latest(doc)
    print(json.dumps({k: doc[k] for k in
                      ("status", "generated_at", "checks_total", "checks_ok",
                       "checks_failed", "checks_warn", "elapsed_ms", "groups")}, ensure_ascii=False))
    if doc["failed"]:
        print(json.dumps({"failed": doc["failed"]}, ensure_ascii=False))
    return 0 if doc["checks_failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
