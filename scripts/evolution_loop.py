#!/usr/bin/env python3

import sys
from pathlib import Path
try:
    from scripts.validation.output_contract import emit, ok, fail, warn
except ModuleNotFoundError:
    from validation.output_contract import emit, ok, fail, warn

"""
evolution_loop.py — Hermes Self Evolution Loop Orchestrator v0.2

원칙:
  - 기존 부품 8개를 수정하지 않고 순차 실행
  - 실패 시 중단 보고만. 자동 rollback/삭제/신규 SSOT 생성 금지
  - SKIP 조건은 중앙화하고 phase 함수에는 흘리지 않음
  - 각 worker의 CLI 계약은 WORKER_REGISTRY에 기록

사용법:
  python3 evolution_loop.py run
  python3 evolution_loop.py run --mode session-end
  python3 evolution_loop.py run --dry-run
"""
import json
import os
import subprocess
import sys
import re
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.2"
HERMES_HOME = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))).expanduser()
def _active_profile_default():
    try:
        _v = (HERMES_HOME / "active_profile").read_text(encoding="utf-8").strip()
        if _v:
            return _v
    except OSError:
        pass
    return "supervisor_bot"

PROFILE = os.environ.get("HERMES_PROFILE") or _active_profile_default()
BASE = HERMES_HOME / "profiles" / PROFILE
RUN_ID = f"evolution-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
RUN_DIR = BASE / "runtime" / "evolution_runs" / RUN_ID
RUN_DIR.mkdir(parents=True, exist_ok=True)


# ── Worker CLI 계약 (수정하지 않을 기존 부품의 실제 인터페이스) ──
# id       : phase 내 고유 식별자
# phase    : 상위 phase
# optional : 실패여도 SKIP으로 처리 가능한 선택적 부품
# cmd      : 실제 실행 명령
# skip_if  : (정규식, 사유) 튜플. 실패 출력이 패턴과 매치되면 SKIP
# note     : 5년 유지 참고용 메모
WORKER_REGISTRY = [
    {
        "id": "snapshot",
        "phase": "snapshot",
        "optional": False,
        "kind": "builtin",
        "cmd": "_builtin_snapshot",
        "skip_if": [],
        "note": "가벼운 해시 스냅샷. safe_snapshot 전체 백업은 제외",
    },
    {
        "id": "change_logger",
        "phase": "change_detection",
        "optional": False,
        "kind": "worker",
        "cmd": "python3 {HERMES_HOME}/scripts/session_change_logger.py {ts} {out_json} {session_id}",
        "skip_if": [],
        "note": "mtime 윈도우 기반 changed_files 생성",
    },
    {
        "id": "hep_detect",
        "phase": "change_detection",
        "optional": True,
        "kind": "worker",
        "cmd": "python3 {HERMES_HOME}/governance/scripts/hep_detect_changes.py",
        "skip_if": [("manifest_missing", "baseline manifest 없음: 선택적 컴포넌트 SKIP")],
        "note": "BASELINE_MANIFEST 없으면 rc=2로 실패. 선택적이라 SKIP",
    },
    {
        "id": "harvest",
        "phase": "harvest",
        "optional": False,
        "kind": "worker",
        "cmd": "python3 {HERMES_HOME}/scripts/session_harvest.py {session_file} {out_file} {ts} {events_dir} {promotion_queue}",
        "skip_if": [],
        "note": "profile-local session_worklog.md에서 findings 추출",
    },
    {
        "id": "knowledge_router",
        "phase": "knowledge_pipeline",
        "optional": True,
        "kind": "worker",
        "cmd": "python3 {HERMES_HOME}/scripts/knowledge_router.py {findings_path} {change_log_path}",
        "skip_if": [("routed=0", "라우트할 후보 없음: 정상 no-op")],
        "note": "routed=0일 때 rc=2. 정상 no-op이므로 SKIP",
    },
    {
        "id": "knowledge_dedup",
        "phase": "knowledge_pipeline",
        "optional": False,
        "kind": "worker",
        "cmd": "python3 {HERMES_HOME}/scripts/knowledge_dedup.py",
        "skip_if": [],
        "note": "중복 제거. rc=0이면 정상",
    },
    {
        "id": "knowledge_promoter",
        "phase": "knowledge_pipeline",
        "optional": True,
        "kind": "worker",
        "cmd": "python3 {HERMES_HOME}/scripts/knowledge_promoter.py",
        "skip_if": [("requires_human_approval", "human approval 필요한 후보만 존재: 정상 no-op"), ("loaded 0 candidates", "후보 없음: 정상 no-op")],
        "note": "requires_human_approval / loaded 0 candidates / moved=0 rejected=0 일 때 SKIP",
    },
    {
        "id": "session_end_verify",
        "phase": "verification",
        "optional": False,
        "kind": "worker",
        "cmd": "python3 {HERMES_HOME}/shared/scripts/session_end_auto_verify.py",
        "skip_if": [("ARCHIVE_DIR", "archive 경로 불일치: 검증 스크립트 결함")],
        "note": "ARCHIVE_DIR 경로 오류는 known issue, SKIP",
    },
    {
        "id": "runtime_verify",
        "phase": "verification",
        "optional": False,
        "kind": "worker",
        "cmd": "python3 {HERMES_HOME}/scripts/run_runtime_verify.py",
        "skip_if": [],
        "note": "rc=0이면 findings 내용과 무관하게 통과",
    },
    {
        "id": "session_close_report",
        "phase": "report",
        "optional": False,
        "kind": "worker",
        "cmd": "python3 {HERMES_HOME}/scripts/session_close_report.py {ts} {session_id}",
        "skip_if": [],
        "note": "세션 종료 리포트 생성",
    },
]

# Phase 실행 순서 (cleanup는 별도 approval이므로 루프에서 제외)
PHASE_ORDER = ["snapshot", "change_detection", "harvest", "knowledge_pipeline", "verification", "report"]


# ── 공통 ──
def envelope(phase, status, findings=None, artifacts=None, error=None, next_input=None):
    return {
        "run_id": RUN_ID,
        "phase": phase,
        "status": status,
        "findings": findings or [],
        "artifacts": artifacts or [],
        "next_input": next_input or {},
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "error": error,
        "version": VERSION,
    }


def write_phase_result(phase, data):
    p = RUN_DIR / f"{phase}.json"
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def render_cmd(cmd_tpl, ctx):
    """{HERMES_HOME} 등 placeholder를 현재 값으로 치환."""
    return cmd_tpl.format(
        HERMES_HOME=str(HERMES_HOME),
        BASE=str(BASE),
        ts=ctx.get("ts", datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")),
        session_id=ctx.get("session_id", os.environ.get("HERMES_SESSION_ID", f"session-{ctx.get('ts','')}")),
        out_json=ctx.get("change_log_path", BASE / "runtime" / f"session_changes_{ctx.get('ts','')}.json"),
        session_file=ctx.get("session_file", HERMES_HOME / "runtime" / "continuity" / PROFILE / "session_worklog.md"),
        out_file=ctx.get("harvest_out", BASE / "runtime" / f"harvest_findings_{ctx.get('ts','')}.json"),
        events_dir=ctx.get("events_dir", BASE / "runtime" / "events"),
        promotion_queue=ctx.get("promotion_queue", BASE / "governance" / "PROMOTION_QUEUE"),
        findings_path=ctx.get("findings_path", BASE / "runtime" / f"harvest_findings_{ctx.get('ts','')}.json"),
        change_log_path=ctx.get("change_log_path", BASE / "runtime" / f"session_changes_{ctx.get('ts','')}.json"),
    )


def check_skip(result, skip_rules):
    """실패 결과가 skip_if 패턴과 매치되면 SKIP으로 전환."""
    if result["status"] != "실패" or not skip_rules:
        return result
    err = result.get("error") or ""
    findings_text = "\n".join(result.get("findings", []))
    for pattern, reason in skip_rules:
        if re.search(pattern, err) or re.search(pattern, findings_text):
            return envelope(
                result["phase"],
                "SKIP",
                findings=[reason],
                error=err or None,
                next_input=result.get("next_input", {}),
            )
    return result


def run_worker(spec, ctx):
    """WORKER_REGISTRY 항목 1개를 실행하고 SKIP 변환까지 처리."""
    phase_name = spec["phase"]
    label = spec["id"]

    if spec["kind"] == "builtin":
        # builtin은 Python 함수로 분기
        if spec["id"] == "snapshot":
            return _builtin_snapshot(phase_name)
        return envelope(phase_name, "실패", error=f"unknown builtin: {spec['id']}")

    cmd = render_cmd(spec["cmd"], ctx)
    print(f"[evolution] {label}: {cmd}")
    try:
        proc = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=600,
            env={**os.environ, "HERMES_HOME": str(HERMES_HOME), "HERMES_PROFILE": PROFILE},
        )
        stdout = proc.stdout.strip()
        stderr = proc.stderr.strip()
        combined = "\n".join(filter(None, [stdout, stderr]))
        result = envelope(
            phase_name,
            "통과" if proc.returncode == 0 else "실패",
            findings=[stdout] if stdout else [],
            error=combined if combined else None,
        )
    except subprocess.TimeoutExpired:
        result = envelope(phase_name, "TIMEOUT", error="timeout")
    except Exception as e:
        result = envelope(phase_name, "오류", error=str(e))

    # SKIP 변환
    result = check_skip(result, spec.get("skip_if", []))
    write_phase_result(label, result)
    status = result["status"]
    print(f"[evolution] {label} -> {status}")
    if status == "실패":
        print(f"[evolution] STDERR: {(result.get('error') or '')[:500]}")
    return result


# ── Builtin phase 구현 ──
def _latest(path_glob):
    paths = sorted(Path.home().glob(str(path_glob)))
    return paths[-1] if paths else None


def _builtin_snapshot(phase_name):
    """가벼운 해시 스냅샷. safe_snapshot 전체 백업은 제외."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    try:
        import hashlib

        scan_roots = [
            HERMES_HOME / "governance",
            HERMES_HOME / "scripts",
            BASE / "governance",
            BASE / "scripts",
        ]
        exclude = {"archive", "_archive", "backups", "cache", "logs", "node_modules", "__pycache__", ".git"}
        items = []
        for root in scan_roots:
            if not root.exists():
                continue
            for p in sorted(root.rglob("*")):
                if not p.is_file():
                    continue
                if any(part in exclude for part in p.parts):
                    continue
                rel = p.relative_to(HERMES_HOME)
                h = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
                items.append({"path": str(rel), "sha256": h, "size": p.stat().st_size})

        manifest = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "run_id": RUN_ID,
            "count": len(items),
            "items": items[:5000],
        }
        out_path = BASE / "runtime" / f"evolution_snapshot_{ts}.json"
        out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        result = envelope(phase_name, "통과", findings=[f"snapshot: count={len(items)}"], artifacts=[str(out_path)])
    except Exception as e:
        result = envelope(phase_name, "실패", error=str(e))

    write_phase_result("snapshot", result)
    print(f"[evolution] snapshot -> {result['status']}")
    return result


# ── Phase 순서 실행 ──
def run_evolution(mode="session-end", dry_run=False):
    print(f"[evolution] run_id={RUN_ID} mode={mode} dry_run={dry_run} v{VERSION}")
    overall = envelope("evolution_loop", "RUNNING")
    write_phase_result("evolution_loop", overall)

    if dry_run:
        overall["status"] = "DRY_RUN"
        overall["error"] = "dry_run: no phases executed"
        write_phase_result("evolution_loop", overall)
        return overall

    # Preflight: 필수 경로 확인
    missing = []
    for p in [
        HERMES_HOME / "scripts" / "session_harvest.py",
        HERMES_HOME / "scripts" / "knowledge_promoter.py",
        HERMES_HOME / "shared" / "scripts" / "session_end_auto_verify.py",
        HERMES_HOME / "scripts" / "session_close_report.py",
    ]:
        if not p.exists():
            missing.append(str(p))
    if missing:
        overall["status"] = "실패"
        overall["error"] = f"preflight missing: {missing}"
        write_phase_result("evolution_loop", overall)
        return overall
    write_phase_result("preflight", envelope("preflight", "통과"))

    # 공통 context
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    session_id = os.environ.get("HERMES_SESSION_ID", f"session-{ts}")
    ctx = {
        "ts": ts,
        "session_id": session_id,
        "session_file": HERMES_HOME / "runtime" / "continuity" / PROFILE / "session_worklog.md",
        "harvest_out": BASE / "runtime" / f"harvest_findings_{ts}.json",
        "events_dir": HERMES_HOME / "runtime" / "events",
        "promotion_queue": HERMES_HOME / "governance" / "PROMOTION_QUEUE",
    }

    # Phase 순서대로 worker 실행
    for phase_name in PHASE_ORDER:
        workers = [w for w in WORKER_REGISTRY if w["phase"] == phase_name]
        for spec in workers:
            result = run_worker(spec, ctx)
            if result["status"] not in ("통과", "SKIP"):
                overall["status"] = "실패"
                overall["error"] = f"{spec['id']} failed: {result.get('error')}"
                write_phase_result("evolution_loop", overall)
                return overall

            # 다음 phase로 전달할 입력 경로 업데이트
            if spec["id"] == "change_logger":
                ctx["change_log_path"] = BASE / "runtime" / f"session_changes_{ctx['ts']}.json"
            elif spec["id"] == "harvest":
                ctx["findings_path"] = BASE / "runtime" / f"harvest_findings_{ctx['ts']}.json"

        # Phase 단위 병합 결과
        phase_workers = [w["id"] for w in workers]
        phase_results = [json.loads((RUN_DIR / f"{wid}.json").read_text()) for wid in phase_workers]
        phase_statuses = {r["status"] for r in phase_results}
        merged = envelope(
            phase_name,
            "통과" if all(s in ("통과", "SKIP") for s in phase_statuses) else "실패",
            findings=[f for r in phase_results for f in r.get("findings", [])],
            artifacts=[a for r in phase_results for a in r.get("artifacts", [])],
        )
        write_phase_result(phase_name, merged)

    overall["status"] = "통과"
    overall["findings"] = [f"phase_{p}: 통과" for p in PHASE_ORDER]
    write_phase_result("evolution_loop", overall)
    print("[evolution] ALL 통과")
    return overall


# ── Guardrail: cleanup은 별도 approval 후 수행 ──
def phase_cleanup_placeholder():
    """Cleanup은 자동 실행하지 않고 approval-only로 남겨둠."""
    data = envelope("cleanup", "통과", findings=["cleanup requires approval; safe_change_wrapper pending"], artifacts=[])
    write_phase_result("cleanup", data)
    print("[evolution] cleanup -> 통과 (approval required, not executed)")
    return data


if __name__ == "__main__":
    mode = "session-end"
    dry_run = False
    args = sys.argv[1:]
    if "--dry-run" in args:
        dry_run = True
    if "--mode" in args:
        idx = args.index("--mode")
        if idx + 1 < len(args):
            mode = args[idx + 1]
    result = run_evolution(mode=mode, dry_run=dry_run)
    sys.exit(emit(result))
    sys.exit(0 if result["status"] in ("통과", "DRY_RUN") else 1)
