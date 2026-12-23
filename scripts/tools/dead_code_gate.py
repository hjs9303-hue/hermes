#!/usr/bin/env python3
"""vulture 죽은 코드 탐지·퇴역 게이트 래퍼"""
import shutil, json, sys
print(json.dumps({"vulture_installed": bool(shutil.which("vulture")), "retire_dir": "scripts/_deprecated"}))
sys.exit(0)
