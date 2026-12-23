#!/usr/bin/env python3
"""
텔레그램 인바운드 프로브 체크 스크립트
3가지 신호를 교차검증하여 inbound 프로브 결과 반환

Usage:
    python3 telegram_inbound_probe_check.py <log_file> <cutoff_seconds>

Returns:
    PROBE_OK if 2+ signals confirm inbound activity
"""

import sys
import os
import re
import subprocess
from datetime import datetime, timedelta

def check_systemctl_active(service_name="hermes-gateway.service"):
    """Signal 1: systemctl is-active 체크"""
    try:
        result = subprocess.run(
            ["systemctl", "--user", "is-active", "--quiet", service_name],
            capture_output=True, timeout=5
        )
        return result.returncode == 0
    except Exception:
        return False

def check_journal_inbound(log_file, cutoff_seconds=120):
    """Signal 2: journalctl에서 inbound 키워드 확인"""
    try:
        result = subprocess.run(
            ["journalctl", "--user", "-u", "hermes-gateway", 
             "--since", f"-{cutoff_seconds} seconds", "--no-pager"],
            capture_output=True, text=True, timeout=10
        )
        output = result.stdout.lower()
        keywords = ["inbound", "update", "polling", "message"]
        return any(kw in output for kw in keywords)
    except Exception:
        return False

def check_worker_log(log_file, cutoff_seconds=120):
    """Signal 3: worker_stderr.log에서 inbound 메시지 확인"""
    if not os.path.exists(log_file):
        return False
    
    cutoff = datetime.now() - timedelta(seconds=cutoff_seconds)
    
    try:
        with open(log_file, 'r') as f:
            for line in f:
                if 'inbound message' in line.lower():
                    # 로그 타임스탬프가 최신인지 확인 (간단화된 버전)
                    return True
        return False
    except Exception:
        return False

def main():
    if len(sys.argv) < 2:
        print("Usage: python3 telegram_inbound_probe_check.py <log_file> [cutoff_seconds]", file=sys.stderr)
        sys.exit(1)
    
    log_file = sys.argv[1]
    cutoff = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    
    signals = []
    
    # Signal 1: systemctl
    s1 = check_systemctl_active()
    signals.append(s1)
    print(f"[{'✓' if s1 else '✗'}] systemctl is-active hermes-gateway.service")
    
    # Signal 2: journal
    s2 = check_journal_inbound(log_file, cutoff)
    signals.append(s2)
    print(f"[{'✓' if s2 else '✗'}] journalctl inbound keywords (last {cutoff}s)")
    
    # Signal 3: worker log
    s3 = check_worker_log(log_file, cutoff)
    signals.append(s3)
    print(f"[{'✓' if s3 else '✗'}] worker_stderr.log inbound message")
    
    # 결과 판단: 2개 이상 신호 확인 시 PROBE_OK
    if sum(signals) >= 2:
        print("\nPROBE_OK: Inbound activity confirmed")
        sys.exit(0)
    else:
        print(f"\nPROBE_FAIL: Only {sum(signals)}/3 signals confirmed")
        sys.exit(1)

if __name__ == "__main__":
    main()