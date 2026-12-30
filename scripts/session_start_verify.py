#!/usr/bin/env python3
"""
Session Start Verify — 얇은 오케스트레이터.
검증 로직은 각 모듈에 위임하고, 결과만 집계해서 JSON 리포트를 만든다.

실행 순서:
  1. Reality Gate (실측 + 스냅샷)
  2. Evidence Authority (신선성 검사)
  3. Coordination lock
  4. 핵심 구조 검증 (broken 심링크, phantom cron, quarantine 단일 루트, SSOT 심링크)

출력: runtime/registry/session_start_verify_report.json
종료: exit 0=PASS, 1=FAIL
"""
import json, os, subprocess, sys
from pathlib import Path
from datetime import datetime, timezone

HERMES = next(par for par in Path(__file__).resolve().parents if par.name == '.hermes')
if str(HERMES) == '/':
    HERMES = Path.home() / '.hermes'
SCRIPTS = HERMES / 'scripts'
REPORT_DIR = HERMES / 'runtime' / 'registry'
REPORT_DIR.mkdir(parents=True, exist_ok=True)
REPORT_PATH = REPORT_DIR / 'session_start_verify_report.json'
STATE_PATH = HERMES / 'runtime' / 'state' / 'current_state.yaml'

findings = []

# 261230 §21 수리 2건(비활성 크론 스킵 · 옮겨진 스킬 아카이브 탐색) 롤백 스위치.
# ENV=0 또는 SESSION_START_VERIFY_FIX3_V1=0 → 예전 동작 그대로.
_FIX3_ON = (os.environ.get("ENV", "1").strip() != "0"
            and os.environ.get("SESSION_START_VERIFY_FIX3_V1", "1").strip().lower() not in ("0", "false", "off", "no"))

def run_module(name, args_list):
    """모듈을 서브프로세스로 실행하고 결과를 findings에 추가."""
    check_name = name[:-3] if name.endswith('.py') else name
    cmd = [sys.executable, str(SCRIPTS / name)] + args_list
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        stdout = p.stdout.strip()
        stderr = p.stderr.strip()
        if p.returncode == 0:
            findings.append({'check': check_name, 'status': 'PASS', 'output': stdout[:500]})
        else:
            findings.append({'check': check_name, 'status': 'FAIL',
                             'output': stdout[:500], 'stderr': stderr[:300]})
    except subprocess.TimeoutExpired:
        findings.append({'check': check_name, 'status': 'FAIL', 'detail': 'timeout'})
    except Exception as e:
        findings.append({'check': check_name, 'status': 'FAIL', 'detail': str(e)})

# 1. Reality Gate
print('[REALITY GATE]')
run_module('reality_gate.py', [])

# 2. Evidence Authority
print('[EVIDENCE AUTHORITY]')
run_module('evidence_authority.py',
           ['--domain', 'runtime', 'service', 'process', 'network', 'filesystem', 'config'])

# 3. Coordination lock
print('[LOCK STATUS]')
try:
    from session_lock_integration import cmd_check
    rc = cmd_check('session-start-check')
    if rc == 0:
        findings.append({'check': 'coordination_lock', 'status': 'PASS'})
    else:
        findings.append({'check': 'coordination_lock', 'status': 'WARN',
                         'detail': f'exit code {rc}'})
except Exception as e:
    findings.append({'check': 'coordination_lock', 'status': 'FAIL', 'detail': str(e)})

# 4. Broken 심링크 (non-quarantine) + self-ref 감지
print('[BROKEN SYMLINKS]')
broken = []
self_ref = []
scan_roots = [
    HERMES / 'runtime',
    HERMES / 'profiles',
    HERMES / 'scripts',
    HERMES / 'services',
    HERMES / 'governance',
    HERMES / 'cron',
    HERMES / 'dashboard',
    HERMES / 'data',
]
_nas_ok = os.path.ismount('/mnt/nas_10tb')
_WL = ('.tmp', '.bak', '_bak', '/아카이브/', '/archive/', '스킬_원본보관_')


def _symlink_whitelisted(rel):
    return any(w in ('/' + rel) for w in _WL)


for root in scan_roots:
    if not root.exists():
        continue
    for p in root.rglob('*'):
        if p.is_symlink():
            try:
                target = p.readlink()
                if not p.exists():
                    rel = str(p.relative_to(HERMES))
                    if ('quarantine' not in rel and 'archive' not in rel
                            and 'runtime/backups' not in rel and 'Singleton' not in rel
                            and not _symlink_whitelisted(rel)):
                        target_str = str(target)
                        if not target_str.startswith('/mnt/') and not target_str.startswith('/media/'):
                            broken.append(rel)
                rel = str(p.relative_to(HERMES))
                if any(rel.startswith(prefix) for prefix in ['governance/RULE/', 'runtime/registry/', 'scripts/']):
                    if str(target) == str(p):
                        self_ref.append(rel)
            except Exception:
                pass
findings.append({'check': 'broken_symlinks_non_quarantine',
                 'status': 'PASS' if not broken else 'WARN',
                 'count': len(broken), 'paths': broken[:20]})
try:
    _bsr = HERMES / 'state' / 'broken_symlinks_report.json'
    _bsr.parent.mkdir(parents=True, exist_ok=True)
    _bsr.write_text(json.dumps({'ts': datetime.now(timezone.utc).isoformat(),
        'nas_mounted': _nas_ok, 'count': len(broken), 'paths': broken[:50]}, ensure_ascii=False, indent=1), encoding='utf-8')
except Exception:
    pass
if self_ref:
    findings.append({'check': 'self_ref_symlinks_policy',
                     'status': 'FAIL',
                     'count': len(self_ref), 'paths': self_ref[:10]})

# 5. Phantom cron (6개 프로필 각각 확인)
print('[PHANTOM CRON]')
phantom_total = []
phantom_disabled = []
for profile in ['supervisor_bot', 'hermes_gpt12_bot', 'hermes_gpt3_bot',
                 'hermes_gpt4_bot', 'jiwoo_hermes_bot', 'jiwoo_investing_bot']:
    cron_json = HERMES / 'profiles' / profile / 'cron' / 'jobs.json'
    if not cron_json.exists():
        continue
    try:
        jobs = json.loads(cron_json.read_text()).get('jobs', [])
        for job in jobs:
            script = job.get('script', '')
            if not script:
                continue
            # Preserve subdirectory paths (e.g. "chart/watch_checker.py")
            script_path = Path(script)
            script_name = script_path.name.split()[0] if script_path.name else script_path.name
            if script_path.is_absolute():
                resolved = script_path
            else:
                resolved = (HERMES / 'scripts' / script)
                if not resolved.exists():
                    resolved = (HERMES / 'governance' / 'scripts' / script)
                if not resolved.exists():
                    resolved = (HERMES / 'profiles' / profile / 'scripts' / script)
            if not resolved.exists():
                # 261230 §21: 의도적으로 꺼 둔 크론(enabled=false / state=paused|disabled)의
                # 누락 스크립트는 FAIL이 아니라 경고 목록에만 남긴다. 활성 크론 누락은 그대로 FAIL.
                if _FIX3_ON and (job.get('enabled') is False
                                 or str(job.get('state') or '').strip().lower() in ('paused', 'disabled')):
                    phantom_disabled.append(f"{profile}:{script}")
                    continue
                phantom_total.append(f"{profile}:{script}")
    except Exception as e:
        phantom_total.append(f"{profile}:parse_error")
findings.append({'check': 'phantom_cron',
                 'status': 'PASS' if not phantom_total else 'FAIL',
                 'count': len(phantom_total), 'paths': phantom_total[:10],
                 'disabled_skipped': len(phantom_disabled),
                 'disabled_paths': phantom_disabled[:10]})

# 6. Quarantine 단일 루트
print('[QUARANTINE ROOT]')
quarantine_roots = sorted({str(p.relative_to(HERMES))
                           for p in [HERMES / 'runtime' / 'quarantine']
                           if p.exists() and (p.is_dir() or p.is_symlink())})
q_count = len(quarantine_roots)
findings.append({'check': 'quarantine_single_root',
                 'status': 'PASS' if q_count == 1 else 'FAIL',
                 'count': q_count, 'roots': quarantine_roots})

# 7. SSOT_REGISTRY 심링크 정합 (6개 프로필)
print('[SSOT REGISTRY]')
canonical = (HERMES / 'runtime' / 'registry' / 'SSOT_REGISTRY.yaml').resolve()
ssot_ok = True
ssot_details = []
for profile in ['supervisor_bot', 'hermes_gpt12_bot', 'hermes_gpt3_bot',
                 'hermes_gpt4_bot', 'jiwoo_hermes_bot', 'jiwoo_investing_bot']:
    link = HERMES / 'profiles' / profile / 'governance' / 'SSOT_REGISTRY.yaml'
    if not link.parent.exists():
        ssot_details.append(f"{profile}: no governance dir, probe skipped")
        continue
    if link.exists() and link.is_symlink():
        try:
            resolved = link.resolve()
            ok = resolved == canonical
            if not ok:
                ssot_ok = False
                ssot_details.append(f"{profile}: {resolved}")
        except Exception as e:
            ssot_ok = False
            ssot_details.append(f"{profile}: {e}")
    else:
        canonical_exists = canonical.exists()
        if canonical_exists:
            ssot_ok = False
            ssot_details.append(f"{profile}: missing profile-local symlink to canonical")
        else:
            ssot_details.append(f"{profile}: canonical SSOT_REGISTRY.yaml missing; probe skipped")
findings.append({'check': 'ssot_registry_symlink',
                 'status': 'PASS' if ssot_ok else 'FAIL',
                 'detail': ssot_details[:10]})

# 8. SESSION_RESUME.md probe + pre-flight 실행
print('[SESSION RESUME PROBE]')
resume_ok = True
resume_details = []
preflight_fail = False
for profile in ['supervisor_bot', 'hermes_gpt12_bot', 'hermes_gpt3_bot',
                 'hermes_gpt4_bot', 'jiwoo_hermes_bot', 'jiwoo_investing_bot']:
    resume_path = HERMES / 'profiles' / profile / 'SESSION_RESUME.md'
    if not (HERMES / 'profiles' / profile / 'config.yaml').exists():
        resume_details.append(f'{profile}: 프로필 없음(은퇴) — 건너뜀')
        continue
    if not resume_path.exists():
        resume_ok = False
        resume_details.append(f'{profile}: missing')
    elif resume_path.is_symlink() and not resume_path.resolve().exists():
        resume_ok = False
        resume_details.append(f'{profile}: broken symlink')
    else:
        # 프로필별 SESSION_RESUME.md 존재 확인 (내용은 hooks에서 처리)
        pass
findings.append({'check': 'session_resume_probe',
                 'status': 'PASS' if resume_ok else 'FAIL',
                 'detail': resume_details[:10]})

# 8b. SESSION_RESUME.md "다음 세션 시작 시" 섹션 확인 + pre-flight 자동 실행
print('[PREFLIGHT AUTO CHECK]')
preflight_script = HERMES / 'shared/scripts/preflight_verify.py'
preflight_ok = True
preflight_details = []
if preflight_script.exists():
    try:
        p = subprocess.run([sys.executable, str(preflight_script)],
                           capture_output=True, text=True, timeout=60)
        if p.returncode != 0:
            preflight_ok = False
            preflight_details.append(f'preflight FAIL: {p.stdout.strip()[:200]} {p.stderr.strip()[:100]}')
        else:
            preflight_details.append('preflight PASS')
    except subprocess.TimeoutExpired:
        preflight_ok = False
        preflight_details.append('preflight timeout')
    except Exception as e:
        preflight_ok = False
        preflight_details.append(f'preflight error: {e}')
else:
    preflight_ok = False
    preflight_details.append('preflight_verify.py missing')
findings.append({'check': 'preflight_auto_check',
                 'status': 'PASS' if preflight_ok else 'FAIL',
                 'detail': preflight_details[:10]})

# 9. Investigation map probe
print('[INVESTIGATION MAP]')
investigation_dir = HERMES / 'governance' / 'investigation'
investigation_index = investigation_dir / 'INDEX.yaml'
investigation_ok = investigation_dir.exists() and investigation_index.exists()
investigation_details = []
if investigation_ok:
    lookup_path = SCRIPTS / 'investigation_lookup.py'
    if not lookup_path.exists():
        investigation_ok = False
        investigation_details.append('investigation_lookup.py missing')
    else:
        try:
            p = subprocess.run([sys.executable, str(lookup_path), 'search', 'test'],
                               capture_output=True, text=True, timeout=10)
            if p.returncode != 0:
                investigation_ok = False
                investigation_details.append(f'lookup failed: {p.stderr.strip()[:120]}')
            elif '"hits": []' not in p.stdout and '[]' not in p.stdout:
                investigation_details.append('search returned non-empty hits for probe keyword')
        except Exception as e:
            investigation_ok = False
            investigation_details.append(str(e))
else:
    investigation_details.append('governance/investigation/INDEX.yaml missing')
findings.append({'check': 'investigation_map',
                 'status': 'PASS' if investigation_ok else 'WARN',
                 'detail': investigation_details[:10]})

# 10. Anti-pattern checks (5가지 반복 실수 자동 탐지)
print('[ANTI-PATTERN CHECKS]')
_ANALYSIS_DIR = HERMES / 'analysis' / 'technical'
_LIBS_DIR = HERMES / 'libs' / 'analysis' / 'technical'
_SKILLS_ROOT = HERMES / 'skills'
_DISPATCHER_ENV = HERMES / 'runtime' / 'config' / 'bots' / 'telegram_dispatcher.env'
_ENV_FILE = HERMES / '.env'

# 10a. analysis_path: 정본 = import = 실제 위치
analysis_path_ok = True
analysis_path_detail = []
if not _ANALYSIS_DIR.is_dir() or _ANALYSIS_DIR.is_symlink():
    analysis_path_ok = False
    analysis_path_detail.append('analysis/technical is not a real directory')
if _LIBS_DIR.exists():
    analysis_path_ok = False
    analysis_path_detail.append('libs/analysis/technical still exists')
findings.append({'check': 'analysis_path_consistency',
                 'status': 'PASS' if analysis_path_ok else 'FAIL',
                 'detail': analysis_path_detail[:5]})

# 10b. no_libs_imports: libs.analysis.technical.* 잔여
import re as _re
_skip_files = {
    HERMES / 'scripts' / 'session_start_verify.py',
    HERMES / 'scripts' / 'validation' / 'analysis_path_sanity_check.py',
}
libs_hits = []
for _d in [_ANALYSIS_DIR, HERMES / 'scripts', HERMES / 'services', HERMES / 'profiles', HERMES / 'plugins']:
    if not _d.exists():
        continue
    for _f in _d.rglob('*.py'):
        if '__pycache__' in str(_f):
            continue
        if _f in _skip_files:
            continue
        try:
            _txt = _f.read_text(encoding='utf-8')
        except Exception:
            continue
        if _re.search(r'libs\.analysis\.technical\.', _txt):
            libs_hits.append(str(_f.relative_to(HERMES)))
findings.append({'check': 'no_libs_analysis_imports',
                 'status': 'PASS' if not libs_hits else 'FAIL',
                 'count': len(libs_hits), 'paths': libs_hits[:5]})

# 10c. dispatcher_env: HERMES_PROFILE 하드코딩 없음
dispatcher_ok = True
dispatcher_detail = []
if _DISPATCHER_ENV.exists():
    _text = _DISPATCHER_ENV.read_text(encoding='utf-8')
    for _line in _text.splitlines():
        _line = _line.strip()
        if _line.startswith('#') or not _line or '=' not in _line:
            continue
        if _line.startswith('HERMES_PROFILE='):
            _val = _line.split('=', 1)[1].strip()
            if _val:
                dispatcher_ok = False
                dispatcher_detail.append(f'HERMES_PROFILE={_val}')
findings.append({'check': 'dispatcher_env_no_hardcode',
                 'status': 'PASS' if dispatcher_ok else 'FAIL',
                 'detail': dispatcher_detail[:3]})

# 10d. skills_loaded: 필수 스킬 존재 (재귀 검색)
_required_skills = [
    'investment-technical-analysis-engine-maintenance',
    'investment-chart-report-contract',
    'system-investigation-navigation',
]
_skills_missing = []
_skills_archived = []
_archive_roots = sorted(HERMES.glob('skills_archive_*'))
if _FIX3_ON:
    # 261230 §21: 12-24에 archive/legacy_rules_* 아래로 옮겨진 skills_archive_* 도 찾는다(위치만 다름).
    _archive_roots += [p for p in sorted(HERMES.glob('archive/**/skills_archive_*')) if p not in _archive_roots]
for _skill in _required_skills:
    _found = list(_SKILLS_ROOT.rglob(f'{_skill}/SKILL.md')) if _SKILLS_ROOT.exists() else []
    if _found:
        continue
    # 2026-12-10 스킬 정리 때 아카이브로 옮긴 것은 '없는 것'이 아니다 — 위치만 다르다
    _in_archive = []
    for _ar in _archive_roots:
        _in_archive = list(_ar.rglob(f'{_skill}/SKILL.md'))
        if _in_archive:
            break
    if _in_archive:
        _skills_archived.append(f'{_skill} @ {_in_archive[0].parent.parent.name}')
    else:
        _skills_missing.append(_skill)
findings.append({'check': 'required_skills_present',
                 'status': 'PASS' if not _skills_missing else 'FAIL',
                 'missing': _skills_missing[:5],
                 'archived': _skills_archived[:5],
                 'note': '아카이브(skills_archive_*)에 있는 스킬은 존재로 본다'})

# 10e. db_password_unified: .env와 gateway runtime 일치
db_pw_ok = True
db_pw_detail = []
if _ENV_FILE.exists():
    _env_text = _ENV_FILE.read_text(encoding='utf-8')
    _pw_match = __import__('re').search(r'^DB_PASSWORD=(.+)$', _env_text, __import__('re').MULTILINE)
    if _pw_match:
        _canonical_pw = _pw_match.group(1).strip().strip('"\'')
        if not _canonical_pw:
            db_pw_ok = False
            db_pw_detail.append('.env DB_PASSWORD empty')
    else:
        db_pw_ok = False
        db_pw_detail.append('.env DB_PASSWORD missing')
else:
    db_pw_ok = False
    db_pw_detail.append('.env missing')
findings.append({'check': 'db_password_unified',
                 'status': 'PASS' if db_pw_ok else 'FAIL',
                 'detail': db_pw_detail[:3]})

# 10f. git_uncommitted_changes: 미커밋 변경 방치 경고
_git_dirty_status = 'PASS'
_git_dirty_detail: list = []
try:
    _git_result = subprocess.run(
        ['git', 'status', '--short'],
        capture_output=True, text=True, timeout=5, cwd=str(HERMES))
    _dirty_lines = [l for l in _git_result.stdout.strip().splitlines() if l.strip()]
    if _dirty_lines:
        _git_dirty_status = 'WARN'
        _git_dirty_detail = [f'{len(_dirty_lines)} uncommitted file(s)'] + _dirty_lines[:5]
except Exception as _ge:
    _git_dirty_detail = [str(_ge)]
findings.append({'check': 'git_uncommitted_changes',
                 'status': _git_dirty_status,
                 'detail': _git_dirty_detail})

# 리포트 저장
report = {
    'timestamp': datetime.now(timezone.utc).isoformat(),
    'status': 'PASS' if all(f.get('status') != 'FAIL' for f in findings) else 'FAIL',
    'findings_count': len(findings),
    'fail_count': sum(1 for f in findings if f.get('status') == 'FAIL'),
    'findings': findings,
}
evidence_manifest_path = HERMES / 'governance' / 'evidence' / 'runtime' / '_manifest_latest.json'
if evidence_manifest_path.exists():
    try:
        manifest = json.loads(evidence_manifest_path.read_text())
        report['evidence'] = {
            'path': manifest.get('runtime', {}).get('snapshot_path', ''),
            'generated_at': manifest.get('timestamp', ''),
        }
    except Exception:
        report['evidence'] = {'path': '', 'generated_at': ''}
else:
    report['evidence'] = {'path': '', 'generated_at': ''}
REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False))

status = report['status']
if status == 'FAIL':
    # 실패 항목별 Finding 자동 생성 (중복 방지)
    for f in findings:
        if f.get('status') == 'FAIL':
            try:
                # 기존 OPEN finding 확인
                list_p = subprocess.run(
                    [sys.executable, str(SCRIPTS / 'finding.py'), 'list', '--status', 'OPEN'],
                    capture_output=True, text=True, timeout=10
                )
                existing = None
                if list_p.returncode == 0:
                    for line in list_p.stdout.strip().splitlines():
                        if f['check'] in line:
                            parts = line.strip().split()
                            if len(parts) >= 2:
                                existing = parts[1]
                            break
                if existing:
                    print(f"  → Existing finding: {existing} (duplicate skipped)")
                    continue
                detail_text = f.get('output', f.get('detail', ''))[:120]
                if not detail_text:
                    detail_text = f.get('check', 'unknown')
                sp = subprocess.run(
                    [sys.executable, str(SCRIPTS / 'finding.py'), 'create',
                     '--type', f['check'],
                     '--source', 'session_start_verify',
                     '--severity', 'medium',
                     '--detail', detail_text],
                    capture_output=True, text=True, timeout=10
                )
                if sp.returncode == 0:
                    print(f"  → Finding created: {sp.stdout.strip()}")
            except Exception:
                pass  # finding 생성 실패가 검증 자체를 막지 않음
# Update current_state.yaml from report
if STATE_PATH.exists():
    try:
        import yaml
        current_state = yaml.safe_load(STATE_PATH.read_text()) or {}
    except Exception:
        current_state = {}
else:
    current_state = {}

current_state.setdefault('system', {})['last_verify'] = datetime.now(timezone.utc).isoformat()
current_state.setdefault('runtime', {}).setdefault('state', {})['status'] = '운영중'
current_state.setdefault('governance', {})['migration_freeze'] = {
    'id': 'MIGRATION-FREEZE-20260806',
    'status': 'ACTIVE'
}

STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
STATE_PATH.write_text(yaml.dump(current_state, default_flow_style=False, allow_unicode=True, sort_keys=False))

print(f"\nSESSION_START_VERIFY: {status} ({report['fail_count']} failures)")
for f in findings:
    icon = '✓' if f['status'] == 'PASS' else ('!' if f['status'] == 'WARN' else '✗')
    print(f"  {icon} {f['check']}: {f['status']}")
_EXIT2 = bool(broken) or (not _nas_ok)
sys.exit(0 if (status == 'PASS' and not _EXIT2) else (1 if status == 'FAIL' else 2))
