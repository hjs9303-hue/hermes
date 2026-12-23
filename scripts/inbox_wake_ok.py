#!/usr/bin/env python3
"""261214-214 확인 명령 — 쪽지함 긴급 깨우기 4요소를 실제로 확인한다.

마지막 줄에 JSON 한 줄을 찍는다(hq_check_all.py 묶음의 규약).
{"ok": true/false, "실패": [...]}
"""
import json
import os
import sys

# 261220-1075: 모르는 인자로 검사 본문을 돌려 성공으로 위장하지 않는다.
if len(sys.argv) > 1:
    if sys.argv[1:] in (["-h"], ["--help"]):
        print("사용법: inbox_wake_ok.py  (인자 없이 쪽지함 깨우기 확인 실행)")
        sys.exit(0)
    print("사용법: inbox_wake_ok.py  (인자 없이 쪽지함 깨우기 확인 실행)", file=sys.stderr)
    sys.exit(2)

sys.path.insert(0, "/home/fred9303")
try:
    from bridge_modules import inbox_mod as m
except Exception as e:
    print(json.dumps({"ok": False, "실패": ["import: " + str(e)[:120]]}, ensure_ascii=False))
    sys.exit(1)

fails = []
if m.level_of({"urgent": True}) != "now": fails.append("level urgent->now")
if m.level_of({"level": "digest"}) != "digest": fails.append("level digest")
if m.level_of({}) != "next": fails.append("level default next")
if not callable(getattr(m, "_wake", None)): fails.append("_wake missing")
if not m.WAKE_UNITS: fails.append("WAKE_UNITS empty")
# 2026-12-18 (keyring1, factory check): retired agents (gemini_2~5) have their
# units removed on purpose, but this check kept reporting "unit missing" every
# 5 minutes. Skip agents listed as retired in team_roster. WAKE_UNITS itself is
# untouched so a revived name is still caught.
try:
    from bridge_modules import team_roster as _tr
    _retired = set(getattr(_tr, "retired_names", lambda: [])() or [])
except Exception:
    _retired = {"gemini", "gemini_2", "gemini_3", "gemini_4", "gemini_5"}
for _agent, u in m.WAKE_UNITS.items():
    if _agent in _retired:
        continue
    if not os.path.exists("/home/fred9303/.config/systemd/user/" + u):
        fails.append("unit missing: " + u)
a = "kr2_verify_tmp"
m.mark_read(a, ["v1"]); m.mark_read(a, ["v1", "v2"])
if set(m.read_state(a)) != {"v1", "v2"}: fails.append("mark_read")
p = "/home/fred9303/.hermes/inbox/%s.read.json" % a
if os.path.exists(p): os.remove(p)
rows = m.read("keyring_2", limit=3)
if rows and not all("thread_id" in r for r in rows): fails.append("thread_id lost")
if not os.path.exists(m.WAKE_LOG): fails.append("wake log missing")

print("VERDICT", "OK" if not fails else "FAIL")
print(json.dumps({"ok": not fails, "실패": fails}, ensure_ascii=False))
sys.exit(0 if not fails else 1)
