# -*- coding: utf-8 -*-
"""261219-893 4) 막힘 즉시 보고 훅 — release/보류/실패/락 충돌 시 team_bus #총괄 로 ask.

쓰는 법:
  python3 block_report.py <티켓번호> "<원인 요약>" [--from 이름]

- 조용한 반납 금지: 막히면 이 스크립트를 불러 #총괄 에 ask(wake) 를 보낸다.
- team_bus.ask 의 왕복 상한·중복 금지를 그대로 쓴다(티켓당 2왕복).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def report(ticket, reason, who=""):
    import importlib; team_bus = importlib.import_module("team_bus")
    msg = "[막힘보고] %s %s" % (ticket or "-", (reason or "").strip()[:400])
    return team_bus.ask("#총괄", msg, source=who or "미상", ticket=ticket or "")


def main():
    import importlib; team_bus = importlib.import_module("team_bus")
    a = sys.argv[1:]
    who = ""
    if "--from" in a:
        i = a.index("--from")
        who = a[i + 1] if i + 1 < len(a) else ""
        del a[i:i + 2]
    if len(a) < 2:
        print("쓰기: block_report.py <티켓번호> \"<원인 요약>\" [--from 이름]")
        return 2
    r = report(a[0], " ".join(a[1:]), who)
    print(r)
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
