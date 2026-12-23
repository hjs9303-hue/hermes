#!/usr/bin/env python3
"""sqlite-vec 임베디드 벡터 확장 점검 래퍼"""
import importlib.util, json, sys
print(json.dumps({"sqlite_vec_installed": importlib.util.find_spec("sqlite_vec") is not None}))
sys.exit(0)
