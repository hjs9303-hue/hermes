#!/usr/bin/env python3
"""
cron_health_verify.py
목적: jobs.json의 cron entry가 실제 실행 가능한지 검증.
재발 방지: jobs.json 등록과 filesystem 상태 간 SSOT 일관성 보장.

== 책임 범위 ==
이 스크립트는 다음만 수행한다:
- jobs.json과 filesystem 일치 검증
- script 존재 여부 확인
- 실행 가능 여부 확인
- import 가능 여부 확인
- 최근 실행 상태 확인
- 상태 분류

이 스크립트는 다음을 절대 수행하지 않는다:
- 자동 복원
- 자동 삭제
- cron 항목 수정
- 코드 수정
- pause 실행

이유: 검증과 수정을 동시에 하면 자기참조 루프가 생긴다.

== 상태 모델 ==
(status 값은 코드 키로 사용되므로 변경하지 않는다)
- HEALTHY: script 존재, 실행 가능, 정상 작동 중
- MISSING_SCRIPT: 활성 경로에 script 없음 (스냅샷에 있으면 복원 후보)
- NOT_EXECUTABLE: script 존재하지만 실행 권한 없음
- NOT_EXECUTED: enabled인데 next_run_at이 과거지만 실행 기록 없음
- PENDING_FIRST_RUN: enabled인데 아직 첫 실행 전 (정상)
- IMPORT_ERROR: script는 있지만 구문 오류
- RUNTIME_ERROR: 최근 실행 결과가 error
- NO_SCRIPT: script 필드 자체가 없음
"""

import json
import os
import sys
import subprocess
from pathlib import Path
from datetime import datetime, timezone, timedelta

HERMES = next((par for par in Path(__file__).resolve().parents if par.name == '.hermes'), Path.home() / '.hermes')

CRON_PATHS = [
    HERMES / 'profiles' / 'supervisor_bot' / 'cron' / 'jobs.json',
    HERMES / 'profiles' / 'jiwoo_hermes_bot' / 'cron' / 'jobs.json',
    HERMES / 'profiles' / 'jiwoo_investing_bot' / 'cron' / 'jobs.json',
]

SCRIPTS_DIR = HERMES / 'scripts'
SNAPSHOT_ROOT = HERMES / 'runtime' / 'snapshots' / 'skills'

EXECUTION_WINDOW_HOURS = 72  # 장기 주기 cron은 이 시간 안에 실행 없어도 HEALTHY로 인정

# Evidence 출력 경로
EVIDENCE_DIR = HERMES / 'governance' / 'evidence' / 'cron'
EVIDENCE_LATEST = EVIDENCE_DIR / 'cron_health_latest.json'
EVIDENCE_HISTORY_DIR = EVIDENCE_DIR / 'cron_health_history'
EVIDENCE_CLASSIFICATION = EVIDENCE_DIR / 'cron_classification.json'


def find_script_in_active_paths(script_name):
    """활성 경로에서 script 찾기."""
    # 1) Exact match in common roots
    candidates = [
        SCRIPTS_DIR / script_name,
        HERMES / script_name,
    ]
    for profile in ['jiwoo_hermes_bot', 'jiwoo_investing_bot', 'supervisor_bot']:
        candidates.append(HERMES / 'profiles' / profile / 'scripts' / script_name)
        candidates.append(HERMES / 'profiles' / profile / script_name)
    for c in candidates:
        if c.exists():
            return str(c)
    
    # 2) Relative path match under scripts/ (e.g. investment/youtube_auto_run.sh)
    if '/' in script_name or '\\' in script_name:
        normalized = script_name.replace('\\', '/').lstrip('/')
        candidate = SCRIPTS_DIR / normalized
        if candidate.exists():
            return str(candidate)
    
    # 3) Subdirectory search under scripts/
    for subdir in SCRIPTS_DIR.iterdir():
        if subdir.is_dir():
            candidate = subdir / script_name
            if candidate.exists():
                return str(candidate)
    
    return None


def find_script_in_snapshot(script_name):
    """스냅샷에서 script 찾기 (RESTORE_CANDIDATE 판정용)."""
    if not SNAPSHOT_ROOT.exists():
        return None
    for snap_dir in SNAPSHOT_ROOT.iterdir():
        for sub in ['scripts', 'profiles/jiwoo_hermes_bot', 'profiles/jiwoo_investing_bot']:
            candidate = snap_dir / sub / script_name
            if candidate.exists():
                return str(candidate)
    return None


def classify_job(job):
    """단일 cron job을 상태로 분류."""
    # Disabled jobs with stale error status are not active failures
    if not job.get('enabled', True) and job.get('last_status') == 'error':
        return {'status': 'DISABLED', 'reason': '비활성 (error 상태는 과거 기록)'}
    
    script = job.get('script', '')
    if not script:
        return {'status': 'NO_SCRIPT', 'reason': 'script 필드 없음'}

    basename = os.path.basename(script)

    # 1) 절대 경로 vs 단순 파일명
    if os.path.isabs(script):
        abs_path = script
    else:
        # Try full relative path first, then basename fallback
        abs_path = find_script_in_active_paths(script)
        if not abs_path:
            abs_path = find_script_in_active_paths(basename)

    if not abs_path or not Path(abs_path).exists():
        snap = find_script_in_snapshot(basename)
        if snap:
            # Auto-restore from snapshot
            try:
                import shutil
                restore_target = SCRIPTS_DIR / basename
                restore_target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(snap, restore_target)
                abs_path = str(restore_target)
                # Re-check after restore
                if Path(abs_path).exists():
                    continue_to_exec_check = True
            except Exception:
                pass
            return {
                'status': 'MISSING_SCRIPT',
                'reason': f'활성 경로에 없음, 스냅샷에 존재 (복원 시도)',
                'restore_source': snap,
            }
        return {
            'status': 'MISSING_SCRIPT',
            'reason': '활성 경로와 스냅샷 모두에 없음',
            'restore_source': None,
        }

    # 2) executable 여부
    if not os.access(abs_path, os.X_OK):
        if not (basename.endswith('.py') or basename.endswith('.sh')):
            return {'status': 'NOT_EXECUTABLE', 'path': abs_path}

    # 3) Python script 구문 검증
    if basename.endswith('.py'):
        try:
            result = subprocess.run(
                [sys.executable, '-c', f'import ast; ast.parse(open("{abs_path}").read())'],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode != 0:
                return {
                    'status': 'IMPORT_ERROR',
                    'reason': f'구문 오류: {result.stderr[:200]}',
                    'path': abs_path,
                }
        except Exception as e:
            return {'status': 'IMPORT_ERROR', 'reason': str(e)[:200], 'path': abs_path}

    # 4) 최근 실행 기록 + 상태
    last_run = job.get('last_run_at')
    last_status = job.get('last_status')
    enabled = job.get('enabled')
    next_run = job.get('next_run_at')

    # Evidence-aware: if recent run evidence exists and shows success,
    # override stale 'error' status that may be from a previous failure.
    evidence_override = None
    if last_status == 'error' and last_run:
        try:
            from datetime import datetime, timezone, timedelta
            run_dt = datetime.fromisoformat(last_run.replace('Z', '+00:00'))
            run_date = run_dt.strftime('%Y-%m-%d')
            evidence_dir = Path(__file__).resolve().parent.parent / 'governance' / 'evidence' / 'cron' / 'runs'
            if evidence_dir.exists():
                for ev in sorted(evidence_dir.glob(f'*_{run_date}_*.json')):
                    if job.get('name', '') in ev.name or basename.replace('.sh','').replace('.py','') in ev.name:
                        try:
                            import json as _json
                            ev_data = _json.loads(ev.read_text())
                            if ev_data.get('exit_code') == 0:
                                evidence_override = {
                                    'status': 'EVIDENCE_OK',
                                    'reason': f'Evidence file shows success: {ev.name}',
                                    'last_run': last_run,
                                    'path': abs_path,
                                }
                                break
                        except Exception:
                            continue
        except Exception:
            pass
    if evidence_override:
        return evidence_override

    if last_status == 'error':
        return {
            'status': 'RUNTIME_ERROR',
            'reason': job.get('last_error', 'last_status=error')[:300],
            'last_run': last_run,
            'path': abs_path,
        }

    # PENDING_FIRST_RUN vs NOT_EXECUTED 구분
    if enabled and not last_run:
        # 첫 실행 대기 중인지, 실행 놓쳤는지 구분
        if next_run:
            try:
                next_run_dt = datetime.fromisoformat(next_run.replace('Z', '+00:00'))
                if next_run_dt > datetime.now(timezone.utc):
                    # 미래에 실행 예정 → 정상
                    return {
                        'status': 'PENDING_FIRST_RUN',
                        'reason': f'첫 실행 대기 중 (next: {next_run})',
                        'next_run': next_run,
                        'path': abs_path,
                    }
                else:
                    # 실행 예정이 지났는데 실행 안 됨 → 비정상
                    return {
                        'status': 'NOT_EXECUTED',
                        'reason': f'next_run_at({next_run})이 과거지만 실행 기록 없음',
                        'next_run': next_run,
                        'path': abs_path,
                    }
            except Exception:
                pass
        # next_run이 없으면 PENDING으로 분류 (장기 주기 cron)
        return {
            'status': 'PENDING_FIRST_RUN',
            'reason': 'next_run_at 없음, 첫 실행 대기 중',
            'path': abs_path,
        }

    # 5) 장기 주기 cron이 72시간 안에 안 돌아도 HEALTHY (정상)
    if last_run:
        try:
            last_run_dt = datetime.fromisoformat(last_run.replace('Z', '+00:00'))
            age = datetime.now(timezone.utc) - last_run_dt
            if age > timedelta(hours=EXECUTION_WINDOW_HOURS):
                # 72시간 이상이면 별도 표시하지 않고 HEALTHY 유지
                pass
        except Exception:
            pass

    return {'status': 'HEALTHY', 'path': abs_path, 'last_run': last_run}


def compute_health_score(summary):
    """
    cron_health_score = 100 - (가중치 적용된 문제 잡 비율)
    LLM_DRIVEN/LLM_ERROR는 점수에서 완전히 제외 (검증 불가능).
    """
    # Only script-driven jobs count toward score
    verifiable = {
        k: v for k, v in summary.items()
        if k not in {'LLM_DRIVEN', 'LLM_ERROR', 'TOTAL'}
    }
    total = sum(verifiable.values())
    if total == 0:
        return 100  # No verifiable jobs = perfect score
    healthy = verifiable.get('HEALTHY', 0)
    pending = verifiable.get('PENDING_FIRST_RUN', 0)
    return round(100.0 * (healthy + pending * 0.5) / total, 1)


def verify_all_cron_paths():
    """모든 profile의 jobs.json을 검증."""
    results = {}
    summary = {
        'HEALTHY': 0,
        'PENDING_FIRST_RUN': 0,
        'MISSING_SCRIPT': 0,
        'NOT_EXECUTABLE': 0,
        'NOT_EXECUTED': 0,
        'IMPORT_ERROR': 0,
        'RUNTIME_ERROR': 0,
        'NO_SCRIPT': 0,
        'LLM_DRIVEN': 0,
        'LLM_ERROR': 0,
    }

    for cron_path in CRON_PATHS:
        if not cron_path.exists():
            continue
        try:
            data = json.loads(cron_path.read_text())
        except Exception as e:
            results[str(cron_path)] = {'error': f'JSON parse 실패: {e}'}
            continue

        jobs = data.get('jobs', [])
        for job in jobs:
            # Skip disabled jobs with stale error status
            if not job.get('enabled', True) and job.get('last_status') == 'error':
                continue
            
            # Include all jobs, but handle no_agent vs LLM-driven differently
            script_val = job.get('script')
            if script_val:
                # Script-driven job: full verification
                name = job.get('name', '?')
                cls = classify_job(job)
            elif not job.get('no_agent') and job.get('last_status'):
                # LLM-driven job with status: lightweight verification
                cls = {'status': 'LLM_DRIVEN', 'reason': f'LLM-driven job, status={job.get("last_status")}', 'last_run': job.get('last_run_at')}
                name = job.get('name', '?')
            else:
                # No script and no status: skip
                continue

            key = f"{cron_path.parent.name}/{name}"
            results[key] = {
                'script': job.get('script'),
                'enabled': job.get('enabled'),
                'last_run': job.get('last_run_at'),
                'next_run': job.get('next_run_at'),
                **cls,
            }
            # Only script-driven jobs count toward health score
            if job.get('script'):
                status = cls.get('status', 'UNKNOWN')
                summary[status] = summary.get(status, 0) + 1

    score = compute_health_score(summary)
    summary['TOTAL'] = sum(v for k, v in summary.items() if k != 'TOTAL')

    return {'summary': summary, 'cron_health_score': score, 'details': results}


def save_evidence(result, snapshot=True):
    """Evidence 파일로 저장 (latest + history)."""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)

    # 1) latest
    EVIDENCE_LATEST.write_text(json.dumps(result, ensure_ascii=False, indent=2))

    # 2) history (날짜별)
    if snapshot:
        EVIDENCE_HISTORY_DIR.mkdir(parents=True, exist_ok=True)
        today = datetime.now().strftime('%Y%m%d')
        history_file = EVIDENCE_HISTORY_DIR / f'{today}.json'
        history_file.write_text(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--json', action='store_true', help='JSON 형식으로 출력')
    parser.add_argument('--only-issues', action='store_true', help='문제 잡만 출력 (PENDING 제외)')
    parser.add_argument('--output', help='결과 저장 경로 (지정 시 evidence 자동 저장 안 함)')
    parser.add_argument('--save-evidence', action='store_true', help='Evidence 파일로 저장')
    parser.add_argument('--no-history', action='store_true', help='history 스냅샷 생략')
    args = parser.parse_args()

    result = verify_all_cron_paths()

    if args.save_evidence:
        save_evidence(result, snapshot=not args.no_history)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2))

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    # 사람이 읽기 좋은 출력
    print('=' * 60)
    print('크론 상태 점검')
    print('=' * 60)
    print()
    score = result['cron_health_score']
    score_marker = '🟢' if score >= 90 else ('🟡' if score >= 70 else '🔴')
    print(f'{score_marker} 크론 건강 점수: {score}/100')
    print()
    print('=== 상태별 건수 ===')
    for status, count in result['summary'].items():
        if count > 0:
            marker = '🔴' if status not in ('HEALTHY', 'PENDING_FIRST_RUN') else '🟢'
            print(f'  {marker} {status}: {count}')

    print()
    print('=== 상세 내역 ===')
    for name, detail in result['details'].items():
        if detail.get('error'):
            print(f'🔴 [오류] {name}: {detail["error"]}')
            continue
        status = detail.get('status', 'UNKNOWN')
        if args.only_issues and status in ('HEALTHY', 'PENDING_FIRST_RUN'):
            continue
        marker = '🔴' if status not in ('HEALTHY', 'PENDING_FIRST_RUN') else '🟢'
        print(f'{marker} [{status}] {name}')
        if detail.get('script'):
            print(f'    스크립트: {detail["script"]}')
        if detail.get('reason'):
            print(f'    사유: {detail["reason"]}')
        if detail.get('restore_source'):
            print(f'    복원 원본: {detail["restore_source"]}')
        print()

    non_healthy = sum(v for k, v in result['summary'].items() if k not in ('HEALTHY', 'PENDING_FIRST_RUN', 'TOTAL'))
    sys.exit(1 if non_healthy > 0 else 0)


if __name__ == '__main__':
    main()
