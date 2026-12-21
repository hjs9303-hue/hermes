#!/usr/bin/env python3
"""앱별 접속 카운터 조회 (무토큰). 사용: app_access_report.py [--json]"""
import json, os, sys
STATE = os.path.expanduser("~/.hermes/state/app_access_counts.json")
try: d = json.load(open(STATE, encoding="utf-8"))
except Exception as e:
    print("카운터 파일 없음/읽기 실패:", e); sys.exit(1)
if "--json" in sys.argv:
    print(json.dumps(d, ensure_ascii=False, indent=1)); sys.exit(0)
print("계측 시작:", d.get("since"))
print("%-16s %6s %6s %6s %6s  %s" % ("앱", "총계", "외부", "내부", "점검봇", "마지막 접속"))
for app, a in sorted(d.get("apps", {}).items(), key=lambda x: -x[1].get("total", 0)):
    print("%-16s %6d %6d %6d %6d  %s" % (app, a.get("total",0), a.get("external",0),
          a.get("internal",0), a.get("bot",0), a.get("last","-")))
