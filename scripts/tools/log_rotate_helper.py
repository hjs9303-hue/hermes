#!/usr/bin/env python3
"""loguru 로그 자동 회전 헬퍼 래퍼"""
import importlib.util, json, sys
print(json.dumps({"loguru_installed": importlib.util.find_spec("loguru") is not None, "default_max_mb": 20}))
sys.exit(0)
