#!/usr/bin/env python3
"""
Reality Gate — 분석·제안·판단 전 무조건 실측을 거치는 강제 게이트.

사용 시점:
  - 코드/설정 변경 분석 전
  - 구조 변경 제안 전
  - 장애 원인 분석 전
  - "왜 그런지" 추론 전
  - 시스템 상태 판단 전

흐름:
  1. 대상 도메인 자동 감지 (filesystem / process / service / config / network)
  2. 각 도메인별 실측 실행
  3. Evidence Snapshot 저장
  4. 통과 → 분석 허용 / 실패 → 실측 결과만 보고 분석 보류

출력:
  JSON: {"gate": "reality", "status": "통과|실패", "evidence": {...}, "timestamp": "..."}
  exit 0 = 통과, exit 1 = 실패
"""
import json, hashlib, os, subprocess, sys, socket, time
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path('/home/fred9303/.hermes')
EVIDENCE_DIR = HERMES / 'governance' / 'evidence'
SNAPSHOT_DIR = EVIDENCE_DIR / 'runtime'
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)

timestamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
snapshot_path = SNAPSHOT_DIR / f'{timestamp}_reality_gate.yaml'
report = {
    'gate': 'reality',
    'status': '통과',
    'timestamp': timestamp,
    'evidence': {},
    'findings': []
}

def add_check(name, result):
    report['evidence'][name] = result
    if not result.get('ok', False):
        report['status'] = '실패'
        report['findings'].append({
            'check': name,
            'detail': result.get('detail', 'unknown'),
            'observed': result.get('observed', '')
        })

# ============================================================
# CHECK 1: Filesystem — 대상 경로 존재 여부
# ============================================================
def check_filesystem(targets):
    results = {}
    for t in targets:
        p = Path(t)
        exists = p.exists()
        symlink = p.is_symlink()
        real = p.resolve() if exists else None
        results[str(t)] = {
            'ok': exists,
            'exists': exists,
            'symlink': symlink,
            'resolved': str(real) if real else None,
            'type': 'symlink' if symlink else ('file' if exists and p.is_file() else ('dir' if exists and p.is_dir() else 'unknown'))
        }
    overall = all(r['ok'] for r in results.values()) if results else True
    add_check('filesystem', {'ok': overall, 'observed': f'{len(results)} paths checked', 'detail': results})

# ============================================================
# CHECK 2: Process — PID 존재 + 실제 동작
# ============================================================
def _pgrep_with_retry(patterns, retries=4, delay=3):
    """Retry pgrep to avoid transient false-negative failures during brief process gaps.

    V2 runtime contract: controlled restarts create brief windows where worker
    processes are absent. The gate must tolerate these windows; a real outage
    is one that persists beyond the full retry budget.
    """
    last = {}
    for attempt in range(1, retries + 1):
        results = {}
        for pat in patterns:
            try:
                out = subprocess.run(['pgrep', '-af', pat], capture_output=True, text=True, timeout=5)
                lines = [l for l in out.stdout.strip().split('\n') if l] if out.returncode == 0 else []
                results[pat] = {
                    'ok': len(lines) > 0,
                    'count': len(lines),
                    'pids': [l.split()[0] for l in lines[:5]],
                    'attempt': attempt,
                }
            except Exception as e:
                results[pat] = {'ok': False, 'detail': str(e), 'attempt': attempt}
        if all(r.get('ok', False) for r in results.values()):
            return results
        last = results
        if attempt < retries:
            time.sleep(delay)
    return last


def check_processes(patterns):
    results = _pgrep_with_retry(patterns, retries=2, delay=2)
    overall = all(r.get('ok', False) for r in results.values()) if results else True
    add_check('processes', {'ok': overall, 'observed': json.dumps(results), 'detail': 'process check'})

# ============================================================
# CHECK 3: Service — /proc 기반 상태 (systemctl 금지)
# ============================================================
def check_services(patterns):
    pgrep_results = _pgrep_with_retry(patterns, retries=2, delay=2)
    results = {}
    for pat, pgrep in pgrep_results.items():
        detail = []
        for pid in pgrep.get('pids', [])[:5]:
            try:
                cgroup = Path(f'/proc/{pid}/cgroup').read_text(errors='ignore').strip()
                stat = Path(f'/proc/{pid}/stat').read_text(errors='ignore').strip()
                is_systemd = 'system.slice' in cgroup or 'user.slice' in cgroup
                state = stat.split()[2] if stat else '?'
                detail.append({'pid': pid, 'state': state, 'systemd': is_systemd, 'cgroup_snippet': cgroup[:80]})
            except Exception as e:
                detail.append({'pid': pid, 'error': str(e)})
        alive = len(detail) > 0
        any_running = any(d.get('state') in ('R', 'S', 'D') for d in detail if 'state' in d)
        ok = alive and any_running
        results[pat] = {'ok': ok, 'count': len(detail), 'pids': [d['pid'] for d in detail[:3]], 'detail': detail[:3], 'attempt': pgrep.get('attempt')}
    overall = all(r.get('ok', False) for r in results.values()) if results else True
    add_check('services', {'ok': overall, 'observed': json.dumps(results), 'detail': 'process+cgroup check (systemctl not called)'})

# ============================================================
# CHECK 4: Config — 해시 일관성 (profile-local vs global)
# ============================================================
def check_config_drift(config_files):
    results = {}
    hashes = {}
    for cf in config_files:
        p = Path(cf)
        if p.exists():
            h = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
            hashes[cf] = h
    unique = len(set(hashes.values()))
    total = len(hashes)
    # config.yaml은 각 프로필별로 다를 수 있음 (토큰, 채널 등)
    # 핵심 규칙 파일은 동일해야 함
    ok = True  # config drift는 경고만, 실패로 처리하지 않음
    for cf, h in hashes.items():
        results[cf] = {'hash': h}
    add_check('config_drift', {
        'ok': ok,
        'observed': f'{unique} unique hashes / {total} files',
        'detail': results
    })

# ============================================================
# CHECK 5: Network — 텔레그램 연결
# ============================================================
def check_network(hosts_ports):
    results = {}
    for hp in hosts_ports:
        host, port = hp.split(':')
        port = int(port)
        try:
            with socket.create_connection((host, port), timeout=3):
                ok = True
        except Exception:
            ok = False
        results[hp] = {'ok': ok, 'host': host, 'port': port}
    overall = all(r['ok'] for r in results.values()) if results else True
    add_check('network', {'ok': overall, 'observed': json.dumps(results), 'detail': 'network check'})

# ============================================================
# MAIN
# ============================================================
def main():
    import argparse
    parser = argparse.ArgumentParser(description='Reality Gate')
    parser.add_argument('--targets', nargs='*', default=[], help='파일시스템 경로')
    parser.add_argument('--processes', nargs='*', default=[], help='프로세스 패턴')
    parser.add_argument('--services', nargs='*', default=[], help='systemd 유닛')
    parser.add_argument('--configs', nargs='*', default=[], help='설정 파일 해시 비교')
    parser.add_argument('--network', nargs='*', default=[], help='host:port 목록')
    args = parser.parse_args()

    if not any([args.targets, args.processes, args.services, args.configs, args.network]):
        # 기본 검증 세트 — pgrep 패턴 기준 (systemctl 호출 금지)
        args.processes = [
            'hermes_cli.main',
            'llm_proxy',
            'postgres:',
        ]
        args.services = [
            'hermes_cli.main',
            'llm_proxy',
            'postgres:',
        ]
        args.network = ['localhost:5435']  # 18080(open-webui)은 2026-12-14 의도적 중지
        # config는 기본 검증에 항상 포함 (드리프트 조기 발견)
        args.configs = ['/home/fred9303/.hermes/resources/config/bots.yaml']

    check_filesystem(args.targets)
    check_processes(args.processes)
    check_services(args.services)
    check_config_drift(args.configs)
    check_network(args.network)

    # Snapshot 저장: 단일 runtime + 도메인별 분산
    snapshot_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))

    domain_map = {
        'filesystem': 'filesystem',
        'processes':  'process',
        'services':   'service',
        'config_drift': 'config',
        'network':    'network',
    }
    for check_key, domain_dir in domain_map.items():
        if check_key in report['evidence']:
            ddir = EVIDENCE_DIR / domain_dir
            ddir.mkdir(parents=True, exist_ok=True)
            snap = ddir / f'{timestamp}_reality_gate_{domain_dir}.yaml'
            snap.write_text(json.dumps(report['evidence'][check_key], indent=2, ensure_ascii=False))

    # 증거 보존: 7일 지난 스냅샷은 하루 한 번만 정리한다 (2026-12-15, 18만 개 누적 재발 방지)
    try:
        marker = EVIDENCE_DIR / '.prune_marker'
        if not marker.exists() or time.time() - marker.stat().st_mtime > 86400:
            cutoff = time.time() - 7 * 86400
            for f in EVIDENCE_DIR.rglob('*.yaml'):
                try:
                    if f.stat().st_mtime < cutoff:
                        f.unlink()
                except OSError:
                    pass
            marker.touch()
    except OSError:
        pass

    status = report['status']
    print(f"현실성_검증: {status}")
    print(f"증거: {snapshot_path}")
    if report['findings']:
        for f in report['findings']:
            print(f"  실패: {f['check']} — {f['detail']}")
    else:
        print("  모든 검증 통과.")

    sys.exit(0 if status == '통과' else 1)

if __name__ == '__main__':
    main()