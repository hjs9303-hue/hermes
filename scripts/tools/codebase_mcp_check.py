#!/usr/bin/env python3
"""코드 그래프 MCP 설치 상태 점검 래퍼"""
import shutil, json, sys
exe = shutil.which("codebase-memory-mcp")
print(json.dumps({"installed": bool(exe), "path": exe}))
sys.exit(0)
