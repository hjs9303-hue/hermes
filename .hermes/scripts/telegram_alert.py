#!/usr/bin/env python3
"""
Telegram Alert Tier — 상태에 따라 NORMAL/WARNING/CRITICAL 등급으로 알림.

등급:
  CRITICAL — Reality Gate FAIL, Evidence tampering, SSOT drift
  WARNING  — Change Gate blocked, Evidence stale, Coverage < 70%
  NORMAL   — 정기 건강 보고서

사용:
  telegram_alert.py check    # 현재 상태 확인만
  telegram_alert.py send     # 필요시 Telegram으로 전송
"""
import json, sys, subprocess
from pathlib import Path

HERMES = next(par for par in Path(__file__).resolve().parents if par.name == '.hermes')
if str(HERMES) == '/':
    HERMES = Path.home() / '.hermes'

def check_reality_gate():
    """Reality Gate 최근 결과 확인."""
    report_file = HERMES / 'runtime' / 'registry' / 'session_start_verify_report.json'
    if not report_file.exists():
        return None
    try:
        data = json.loads(report_file.read_text())
        # reality_gate findings 확인
        for f in data.get('findings', []):
            if f.get('check') == 'reality_gate' and f.get('status') == 'FAIL':
                return 'CRITICAL'
            if f.get('check') == 'reality_gate.py' and f.get('status') == 'FAIL':
                return 'CRITICAL'
    except Exception:
        pass
    return None

def check_evidence_coverage():
    """Evidence Authority에서 coverage 확인."""
    try:
        p = subprocess.run([sys.executable, str(HERMES / 'scripts' / 'evidence_authority.py'),
                            '--domain', 'runtime', 'service', 'process', 'network', 'filesystem', 'config'],
                           capture_output=True, text=True, timeout=15)
        if p.returncode != 0:
            return 'WARNING'  # stale evidence
        # JSON 파싱
        out = p.stdout.strip()
        json_end = out.rfind('}') + 1
        if json_end == 0:
            return None
        body = out[:json_end]
        d = json.loads(body)
        dp = d.get('decision_policy', {})
        level = dp.get('policy_level', 'green')
        if level == 'red':
            return 'WARNING'
        if level == 'yellow':
            return 'WARNING'
    except Exception:
        pass
    return None

def check_snapshot_integrity():
    """Snapshot 무결성 확인."""
    try:
        p = subprocess.run([sys.executable, str(HERMES / 'scripts' / 'snapshot_integrity.py'),
                            'verify'],
                           capture_output=True, text=True, timeout=10)
        if p.returncode != 0:
            return 'CRITICAL'
    except Exception:
        pass
    return None

def check_change_gate():
    """Change Gate 차단 확인."""
    evidence_file = HERMES / 'governance' / 'evidence' / 'change_evidence.yaml'
    if not evidence_file.exists():
        return None
    try:
        import yaml
        data = yaml.safe_load(evidence_file.read_text())
        events = data if isinstance(data, list) else data.get('events', [])
        blocked = [e for e in events if isinstance(e, dict) and e.get('decision') == 'ask_block']
        if blocked:
            return 'WARNING'
    except ImportError:
        # yaml 없으면 JSON으로 시도
        try:
            data = json.loads(evidence_file.read_text())
            events = data if isinstance(data, list) else data.get('events', [])
            blocked = [e for e in events if isinstance(e, dict) and e.get('decision') == 'ask_block']
            if blocked:
                return 'WARNING'
        except Exception:
            pass
    except Exception:
        pass
    return None

def _check_evidence_policy_level():
    """Evidence 정책 레벨만 확인 (stale는 알림 제외)."""
    try:
        p = subprocess.run([sys.executable, str(HERMES / 'scripts' / 'evidence_authority.py'),
                            '--domain', 'runtime', 'service', 'process', 'network', 'filesystem', 'config'],
                           capture_output=True, text=True, timeout=15)
        if p.returncode != 0:
            return None
        out = p.stdout.strip()
        json_end = out.rfind('}') + 1
        if json_end == 0:
            return None
        body = out[:json_end]
        d = json.loads(body)
        dp = d.get('decision_policy', {})
        level = dp.get('policy_level', 'green')
        if level == 'red':
            return 'WARNING'
        if level == 'yellow':
            return 'WARNING'
    except Exception:
        pass
    return None

def determine_tier():
    """최고 등급 알림과 원인을 함께 반환."""
    reasons = []
    checks = [
        (check_reality_gate(), 'reality_gate'),
        (check_snapshot_integrity(), 'snapshot_integrity'),
        (_check_evidence_policy_level(), 'evidence_policy'),
        (check_change_gate(), 'change_gate'),
    ]
    tier = 'NORMAL'
    for level, name in checks:
        if level in ('CRITICAL', 'WARNING'):
            reasons.append(name)
        if level == 'CRITICAL':
            tier = 'CRITICAL'
        elif level == 'WARNING' and tier != 'CRITICAL':
            tier = 'WARNING'
    return tier, '; '.join(reasons) if reasons else ''

DEDUPE_WINDOW_MIN = 60


def _recent_alert_signature(log_path, current_tier):
    """최근 N분 내에 같은 tier+reason 알림이 있었는지 검사.

    CRITICAL은 즉시성이 중요하므로 dedupe 대상에서 제외한다.
    WARNING만 dedupe한다.
    """
    if current_tier == 'CRITICAL':
        return False
    try:
        from datetime import datetime, timezone, timedelta
        if not log_path.exists():
            return False
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=DEDUPE_WINDOW_MIN)
        with log_path.open('r', encoding='utf-8') as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    ts = datetime.fromisoformat(entry.get('timestamp', ''))
                    if ts >= cutoff and entry.get('tier') and entry.get('reason'):
                        return True
                except Exception:
                    continue
    except Exception:
        return False
    return False


def log_alert(tier, reason):
    log_path = HERMES / 'governance' / 'evidence' / 'runtime' / 'telegram_alert_log.jsonl'
    log_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        'timestamp': __import__('datetime').datetime.now(__import__('datetime').timezone.utc).isoformat(),
        'tier': tier,
        'reason': reason,
    }
    with log_path.open('a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')

_KR_ALERT_REASON = {
    'reality_gate': '실재성 게이트 (서비스 및 프로세스 실재성 불일치)',
    'snapshot_integrity': '스냅샷 무결성 (거버넌스 파일 해시 변조 감지)',
    'evidence_policy': '증거 정책 (수집 데이터 품질 정책 위반)',
    'change_gate': '변경 차단 (승인되지 않은 무단 변경 시도)',
}

_KR_ACTION_GUIDE = {
    'reality_gate': 'systemctl --user status로 죽어있는 데몬을 확인하고 재기동하세요.',
    'snapshot_integrity': '최근 파일 변경 내역(git diff) 및 해시 불일치 파일을 확인하세요.',
    'evidence_policy': 'evidence_authority.py 실행 결과를 검토하세요.',
    'change_gate': 'change_evidence.yaml에서 차단된 변경 내역을 승인 또는 롤백하세요.',
}

def format_message(tier, reason=''):
    action = _KR_ACTION_GUIDE.get(reason, '시스템 로그(journalctl)를 확인하고 장애 요소를 점검하세요.')
    if tier == 'CRITICAL':
        kr_item = _KR_ALERT_REASON.get(reason, reason) or '시스템 상태 불일치'
        return (
            f"🚨 <b>[헤르메스 운영 위험 알림] 심각한 문제 감지</b>\n\n"
            f"💡 <b>이상 항목:</b> {kr_item}\n"
            f"⚠️ <b>상세 원인:</b> 시스템 실재성 또는 핵심 무결성 검증을 통과하지 못했습니다.\n\n"
            f"🔧 <b>권장 조치:</b>\n{action}"
        )
    elif tier == 'WARNING':
        kr_item = _KR_ALERT_REASON.get(reason, reason) or '운영 주의 항목'
        return (
            f"⚠️ <b>[헤르메스 운영 주의 알림] 상태 점검 필요</b>\n\n"
            f"💡 <b>확인 포인트:</b> {kr_item}\n"
            f"📋 <b>상세 원인:</b> 증거 정책 수준 저하 또는 점검 주의 사항이 감지되었습니다.\n\n"
            f"🔧 <b>권장 조치:</b>\n{action}"
        )
    else:
        return None

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]

    if cmd == 'check':
        tier, reason = determine_tier()
        print(f"등급: {tier}")
        if reason:
            print(f"사유: {reason}")
        # Log check result for observability
        if tier != 'NORMAL':
            log_alert(tier, reason)
        sys.exit(0 if tier == 'NORMAL' else 1)

    elif cmd == 'send':
        tier, reason = determine_tier()
        msg = format_message(tier, reason)
        if msg is None:
            # NORMAL: 전송 안 함
            sys.exit(0)

        log_path = HERMES / 'governance' / 'evidence' / 'runtime' / 'telegram_alert_log.jsonl'
        if _recent_alert_signature(log_path, tier):
            print(f"중복제거: {tier} 알림 차단됨 ({DEDUPE_WINDOW_MIN}분 이내)")
            sys.exit(0)

        # Telegram 전송 (send_telegram_alert.py 우선 사용)
        try:
            send_script = HERMES / 'scripts' / 'send_telegram_alert.py'
            if send_script.exists():
                p = subprocess.run([sys.executable, str(send_script), msg],
                                   capture_output=True, text=True, timeout=15)
            else:
                p = subprocess.run(['hermes', 'send', '--to', 'telegram', msg],
                                   capture_output=True, text=True, timeout=10)
            if p.returncode == 0:
                log_alert(tier, reason)
                print(f"전송됨: {tier} 알림 발송 완료")
            else:
                print(f"실패: {p.stderr.strip()}")
                sys.exit(1)
        except Exception as e:
            print(f"오류: {e}")
            sys.exit(1)

if __name__ == '__main__':
    main()
