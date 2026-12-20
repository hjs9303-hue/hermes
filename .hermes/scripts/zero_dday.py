#!/usr/bin/env python3
"""261219-ZT03: 아내분 시험 D-day(2027-05-15 예상)를 0토큰 JSON으로 갱신."""
import sys
USAGE = """쓰는 법 (recognised-args-only, 261219-1212)
  python3 zero_dday.py          study_dday.json 갱신
그 밖의 인자(--help 포함)는 쓰기 없이 이 도움말만 출력한다."""
if sys.argv[1:] in (["-h"], ["--help"]):
    print(USAGE); raise SystemExit(0)
if sys.argv[1:]:
    print(USAGE); print("잘못된 인자:", " ".join(sys.argv[1:]), file=sys.stderr); raise SystemExit(2)
import json, datetime, os
EXAM = datetime.date(2027, 5, 15)
today = datetime.date.today()
diff = (EXAM - today).days
label = "D-day" if diff == 0 else ("D-%d" % diff if diff > 0 else "D+%d" % -diff)
out = {"exam_date": EXAM.isoformat(), "exam_label": "필기시험(예상)",
       "dday": diff, "dday_label": label, "updated": today.isoformat(),
       "note": "공부앱 사용자(아내분) 필기시험 예상일 기준 남은 날수. zero_dday.py 실행 시 갱신되며, 화면 표시는 날짜로 다시 계산해 오래된 값도 어긋나지 않게 한다."}
path = os.path.expanduser("~/.hermes/services/runtime/dashboard/static/study_modules/data/study_dday.json")
with open(path, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False)
print(json.dumps(out, ensure_ascii=False))
