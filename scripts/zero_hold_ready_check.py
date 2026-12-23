#!/usr/bin/env python3
"""두 상태 전환 후: 보류 재유입 검수기로 위임 (2026-12-22 B갈래)."""
import subprocess,sys,pathlib
sys.exit(subprocess.run([sys.executable,str(pathlib.Path(__file__).parent/"zero_hold_reentry_check.py")], timeout=60).returncode)
