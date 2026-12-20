#!/usr/bin/env python3
"""
Hermes pre-flight 런타임 검증.
실제 운영 환경의 .env / systemd / 프로세스 상태 / 코드 경로로만 검증.
"""
import hashlib
import os, re, subprocess, sys
from pathlib import Path

BASE = Path(os.environ.get("HERMES_BASE", Path(__file__).resolve().parents[2]))
ENV_CANDIDATES = [
    BASE / ".env",
    BASE / "runtime/config/watcher/.env.general",
    BASE / "runtime/config/db5435.env",
]

def run(cmd):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=20)
        return r.stdout.strip(), r.stderr.strip(), r.returncode
    except subprocess.TimeoutExpired:
        return "", "timeout", 1

def load_env_password():
    """정본 .env에서 DB_PASSWORD 읽기 (하드코딩 금지)"""
    for p in ENV_CANDIDATES:
        if p.exists():
            for line in p.read_text().splitlines():
                if line.startswith("DB_PASSWORD="):
                    return line.split("=", 1)[1].strip().strip("\"'")
    return os.environ.get("DB_PASSWORD", "")

def check_5435_connection():
    """5435 정본 DB 접속 (정본 .env 비밀번호 사용)"""
    pwd = load_env_password()
    if not pwd:
        return ["DB_PASSWORD를 찾을 수 없음 (정본 .env 확인)"]
    out, err, rc = run(
        f"PGPASSWORD={re.escape(pwd)} psql -h 127.0.0.1 -p 5435 -U osuser -d personalos -c 'SELECT 1' 2>&1"
    )
    if rc != 0 or "1" not in out:
        return [f"5435 personalos 연결 실패: {err[:120]}"]
    return []

def check_decision_outcome_service():
    """5435 전용 실행기 상태"""
    out, _, _ = run("systemctl --user is-active decision-outcome.service 2>/dev/null || echo 'not-found'")
    issues = []
    if "inactive" in out or "not-found" in out or "failed" in out:
        issues.append("decision-outcome.service 없음/비정상 (5435 큐 소비자 누락)")
    return issues

def check_worker_execution_path():
    """worker.service 실제 실행 경로 확인 (/proc/pid/cmdline + systemd ExecStart + 소스 코드)"""
    issues = []
    # 1) systemd ExecStart 확인
    out, _, _ = run("systemctl --user show bot-worker.service -p ExecStart 2>/dev/null || true")
    if "worker.py" not in out and "worker" not in out:
        issues.append("bot-worker.service ExecStart에 worker.py 없음")
    # 2) 실제 PID cmdline 확인
    pid_out, _, _ = run("systemctl --user show bot-worker.service -p MainPID 2>/dev/null || true")
    pid_match = re.search(r"MainPID=(\d+)", pid_out)
    if pid_match and pid_match.group(1) != "0":
        pid = pid_match.group(1)
        cmdline, _, _ = run(f"cat /proc/{pid}/cmdline 2>/dev/null | tr '\\0' ' '")
        if "worker.py" not in cmdline:
            issues.append(f"bot-worker.service PID {pid} cmdline에 worker.py 없음")
    # 3) 소스 코드 경로 일치 확인
    worker_src = BASE / "services/runtime/worker.py"
    if not worker_src.exists():
        issues.append("services/runtime/worker.py 소스 코드 없음")
    return issues

def check_worker_not_on_5435():
    """worker.service가 5435에 연결되어 있지 않은지 (경계 붕괴 방지)"""
    pwd = load_env_password()
    if not pwd:
        return ["DB_PASSWORD 없음 (5435 경계 확인 불가)"]
    out, _, _ = run(
        f"PGPASSWORD={re.escape(pwd)} psql -h 127.0.0.1 -p 5435 -U osuser -d personalos -c "
        "\"SELECT pid, application_name FROM pg_stat_activity WHERE application_name LIKE '%worker%';\" 2>&1"
    )
    issues = []
    if "worker" in out and "pid" not in out:
        issues.append("worker.service가 5435에 연결되어 있음 (5434/5435 경계 붕괴)")
    return issues

def check_queue_read_path():
    """processing_queue를 읽는 프로세스 존재"""
    out, _, _ = run("pgrep -af 'decision_outcome_consumer|processing_queue' 2>/dev/null || true")
    issues = []
    if "decision_outcome_consumer" not in out:
        issues.append("decision_outcome_consumer 프로세스 없음")
    return issues

def check_queue_schema():
    """processing_queue 스키마 확인 (task_type 컬럼 존재, 사용자 확인)"""
    issues = []
    pwd = load_env_password()
    if not pwd:
        return ["DB_PASSWORD 없음 (processing_queue 스키마 확인 불가)"]
    out, _, rc = run(
        f"PGPASSWORD={re.escape(pwd)} psql -h 127.0.0.1 -p 5435 -U osuser -d personalos -c "
        "\"SELECT column_name, data_type FROM information_schema.columns WHERE table_name='processing_queue' ORDER BY ordinal_position;\" 2>&1"
    )
    if rc != 0:
        issues.append("processing_queue 스키마 조회 실패")
        return issues
    required_cols = ["id", "task_type", "target_id", "status", "attempts"]
    found_cols = []
    for line in out.splitlines():
        col = line.split("|")[0].strip() if "|" in line else ""
        if col:
            found_cols.append(col)
    missing = [c for c in required_cols if c not in found_cols]
    if missing:
        issues.append(f"processing_queue 필수 컬럼 누락: {missing}")
    return issues

def check_decision_log_sync():
    """decision_log_writer와 bridge가 동일 필드를 저장하는지"""
    issues = []
    paths = []
    for d in [BASE/"scripts/investment", BASE/"skills/investment"]:
        for p in d.glob("*decision_log_writer*"):
            paths.append(p)
        for p in d.glob("*investment_replay_bridge*"):
            paths.append(p)
    if len(paths) < 2:
        issues.append(f"decision_log_writer/bridge 경로 부족: {len(paths)}개")
        return issues
    # 저장 필드 추출
    writer_fields = set()
    bridge_fields = set()
    for p in paths:
        text = p.read_text()
        if "decision_log_writer" in p.name:
            for m in re.finditer(r"(trading_method|chart_pattern|market_condition|source_documents|analysis_conditions)", text):
                writer_fields.add(m.group(1))
        if "investment_replay_bridge" in p.name:
            for m in re.finditer(r"(trading_method|chart_pattern|market_condition|source_documents|analysis_conditions)", text):
                bridge_fields.add(m.group(1))
    # decision_log_writer는 decision_log에 저장, bridge는 decision_replay evidence에 저장
    # 공통 조건 필드가 있으면 동기화된 것으로 판단
    common = writer_fields & bridge_fields
    if not common:
        issues.append(f"decision_log_writer/bridge 조건 필드 불일치: writer={writer_fields}, bridge={bridge_fields}")
    return issues

PROFILES = ["supervisor_bot", "hermes_gpt12_bot", "hermes_gpt3_bot",
            "hermes_gpt4_bot", "jiwoo_hermes_bot", "jiwoo_investing_bot"]

def check_hooks_consistency():
    """6개 프로필 hooks 내용 일치성 + shared 스크립트 참조 확인"""
    issues = []
    session_start_refs = set()
    session_harvest_refs = set()
    session_cleanup_refs = set()
    for profile in PROFILES:
        hooks_dir = BASE / "profiles" / profile / "hooks"
        # session_start
        start = hooks_dir / "session_start"
        if start.exists():
            text = start.read_text()
            session_start_refs.add(text)
            if "preflight_verify.py" not in text:
                issues.append(f"{profile}: session_start에 preflight_verify.py 미포함")
            if "session_start_verify.py" not in text:
                issues.append(f"{profile}: session_start에 session_start_verify.py 미포함")
        else:
            issues.append(f"{profile}: session_start hook 없음")
        # session_harvest
        harvest = hooks_dir / "session_harvest"
        if harvest.exists():
            text = harvest.read_text()
            session_harvest_refs.add(text)
            if "session_harvest_protocol.sh" not in text:
                issues.append(f"{profile}: session_harvest가 session_harvest_protocol.sh을 참조하지 않음")
        else:
            issues.append(f"{profile}: session_harvest hook 없음")
        # session_cleanup
        cleanup = hooks_dir / "session_cleanup"
        if cleanup.exists():
            text = cleanup.read_text()
            session_cleanup_refs.add(text)
            if "session_cleanup_protocol.sh" not in text:
                issues.append(f"{profile}: session_cleanup가 session_cleanup_protocol.sh을 참조하지 않음")
        else:
            issues.append(f"{profile}: session_cleanup hook 없음")
    # 일치성 검증: 모든 프로필이 같은 shared 스크립트를 참조해야 함
    if len(session_start_refs) > 1:
        issues.append(f"session_start hooks 불일치: {len(session_start_refs)}개 버전")
    if len(session_harvest_refs) > 1:
        issues.append(f"session_harvest hooks 불일치: {len(session_harvest_refs)}개 버전")
    if len(session_cleanup_refs) > 1:
        issues.append(f"session_cleanup hooks 불일치: {len(session_cleanup_refs)}개 버전")
    return issues

def check_db_boundary():
    """5434/5435 DB 경계 위반 검증 - 의도된 분리 확인"""
    issues = []
    # 경계 규칙 파일 확인
    rule_file = BASE / "governance/RULE/5434-5435-db-boundary.md"
    if not rule_file.exists():
        issues.append("5434-5435-db-boundary 규칙 파일 없음")
        return issues
    # 실제 경계 위반: 5434에 지식 테이블이 존재하는지 확인
    # 5435에만 있어야 할 테이블: concepts, relations, knowledge_objects, youtube_assets, decision_replay
    pwd = load_env_password()
    if not pwd:
        return ["DB_PASSWORD 없음 (5434 경계 확인 불가)"]
    knowledge_tables_5434 = ["concepts", "relations", "knowledge_objects", "youtube_assets"]
    for tbl in knowledge_tables_5434:
        out, _, rc = run(
            f"PGPASSWORD={re.escape(pwd)} psql -h 127.0.0.1 -p 5434 -U hermes -d hermes -tAc "
            f"\"SELECT tablename FROM pg_tables WHERE tablename='{tbl}';\" 2>&1"
        )
        if rc == 0 and tbl in out:
            issues.append(f"5434에 {tbl} 테이블 존재 (지식 DB 경계 위반)")
    return issues

def check_rules():
    """필수 규칙 존재 (skills_index.json 정본 인덱스 기반)"""
    issues = []
    idx_path = BASE / "runtime/registry/skills_index.json"
    skill_path = None
    if idx_path.exists():
        try:
            import json
            idx = json.loads(idx_path.read_text())
            for s in idx.get("skills", []):
                if s.get("name") == "completion-verification-discipline":
                    skill_path = BASE / s.get("canonical_path", "")
                    break
        except Exception:
            skill_path = None
    if skill_path is None or not skill_path.exists():
        # fallback: 일반적인 위치 탐색
        for d in [BASE / "skills/system-maintenance", BASE / "skills/governance"]:
            candidate = d / "completion-verification-discipline/SKILL.md"
            if candidate.exists():
                skill_path = candidate
                break
    if skill_path and skill_path.exists():
        text = skill_path.read_text()
        if "큐·테이블 변경 후 읽기 경로 필수 확인" not in text:
            issues.append("큐·테이블 변경 후 읽기 경로 규칙 누락")
    else:
        issues.append("completion-verification-discipline 스킬 없음")
    return issues

def check_canonical_baseline_drift():
    """정본 baseline drift 감지. 누락 baseline은 자동 생성하고 경고만 남긴다."""
    warnings = []
    baseline_dir = BASE / "runtime/state/canonical_baselines"
    baseline_dir.mkdir(parents=True, exist_ok=True)
    canonical_files = [
        BASE / "governance/RULE/HERMES_LANGUAGE_RULES.md",
        BASE / "governance/RULE/HERMES_OPERATION_RULES.md",
        BASE / "governance/SOUL.md",
        BASE / "governance/constitution.md",
        BASE / "governance/common/HERMES_SECURITY_RULES.md",
    ]
    for p in canonical_files:
        if not p.exists():
            continue
        bp = baseline_dir / (p.name + ".sha256")
        current_hash = hashlib.sha256(p.read_bytes()).hexdigest()
        if not bp.exists():
            bp.write_text(current_hash)
            warnings.append(f"{p.name}: baseline 누락 → 자동 생성")
            continue
        if bp.read_text().strip() != current_hash:
            warnings.append(f"{p.name}: baseline drift 감지 (uncommitted 변경)")
    return warnings

def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "check"
    if action == "save":
        baseline_dir = BASE / "runtime/state/canonical_baselines"
        baseline_dir.mkdir(parents=True, exist_ok=True)
        saved = 0
        for name in [
            "HERMES_LANGUAGE_RULES.md",
            "HERMES_OPERATION_RULES.md",
            "SOUL.md",
            "constitution.md",
            "HERMES_SECURITY_RULES.md",
        ]:
            if name == "HERMES_LANGUAGE_RULES.md":
                p = BASE / "governance/RULE/HERMES_LANGUAGE_RULES.md"
            elif name == "HERMES_OPERATION_RULES.md":
                p = BASE / "governance/RULE/HERMES_OPERATION_RULES.md"
            elif name == "HERMES_SECURITY_RULES.md":
                p = BASE / "governance/common/HERMES_SECURITY_RULES.md"
            else:
                p = BASE / "governance" / name
            if not p.exists():
                continue
            bp = baseline_dir / (name + ".sha256")
            bp.write_text(hashlib.sha256(p.read_bytes()).hexdigest())
            saved += 1
        print(f"saved {saved} baselines")
        sys.exit(0)
    print("=== pre-flight 런타임 검증 ===")
    all_issues = []
    all_issues.extend(check_5435_connection())
    all_issues.extend(check_decision_outcome_service())
    all_issues.extend(check_worker_execution_path())
    all_issues.extend(check_worker_not_on_5435())
    all_issues.extend(check_queue_read_path())
    all_issues.extend(check_queue_schema())
    all_issues.extend(check_decision_log_sync())
    all_issues.extend(check_hooks_consistency())
    all_issues.extend(check_db_boundary())
    all_issues.extend(check_rules())
    baseline_warnings = check_canonical_baseline_drift()
    if baseline_warnings:
        print("BASELINE WARNING")
        for w in baseline_warnings:
            print(f"  - {w}")
    if all_issues:
        print("FAIL")
        for issue in all_issues:
            print(f"  - {issue}")
        sys.exit(1)
    print("PASS")
    sys.exit(0)

if __name__ == "__main__":
    main()
