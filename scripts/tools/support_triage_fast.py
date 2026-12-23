#!/usr/bin/env python3
"""지원팀 3종 선작업 진입점 확인 헬퍼"""
import json, pathlib, sys
h = pathlib.Path.home() / ".hermes"
print(json.dumps({"zero_core": (h/"state/zero_core.json").exists(), "ast_slice": (h/"scripts/tools/ast_slice.py").exists(), "queue_router": (h/"scripts/queue_router.py").exists()}))
sys.exit(0)
