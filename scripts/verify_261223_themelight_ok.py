#!/usr/bin/env python3
"""261223-THEME-LIGHT-FIX1 verify: absorb_gates.check_theme_and_white_cards() ok:true
+ 실브라우저(390x844) 라이트/다크 왕복 확인은 별도 로그(/tmp/kr2_dl.log)로 남겼다."""
import sys, json
sys.path.insert(0, "/home/fred9303/.hermes/scripts/tools")
import absorb_gates as a

r = a.check_theme_and_white_cards()
print(json.dumps(r, ensure_ascii=False))
if not r.get("ok"):
    sys.exit(1)
# 두 theme-switcher 사본이 같은 내용(GLOBAL_LIGHT_SYNC_V1 포함)인지
import hashlib, pathlib
d = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard")
h1 = hashlib.md5((d/"static/shared/theme-switcher.js").read_bytes()).hexdigest()
h2 = hashlib.md5((d/"shift-app/assets/theme-switcher.js").read_bytes()).hexdigest()
print("theme-switcher md5", h1, h2, "same" if h1 == h2 else "DIFF")
if h1 != h2:
    sys.exit(2)
print("PASS 261223-THEME-LIGHT-FIX1")
