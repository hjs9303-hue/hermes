# -*- coding: utf-8 -*-
"""261217-08 회귀 시험 — 퇴역 계정 제외와 '이해 한 줄' 경로.

실제 broadcasts.json 은 건드리지 않는다. 임시 파일에만 쓴다.
실행: python3 ~/.hermes/scripts/test_broadcast_261217_08.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types

SCRIPTS = "/home/fred9303/.hermes/scripts"
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, "/home/fred9303")

import broadcast  # noqa: E402

# 명부는 실제 것(설정 읽기)을 쓰고, 저장소만 임시 파일로 바꾼다.
from bridge_modules import team_roster  # noqa: E402
team_roster.ROSTER = "/home/fred9303/.hermes/registry/teams.json"
team_roster._cache.update(at=0.0, data=None)

TMP = tempfile.mkdtemp(prefix="bc26121708_")
broadcast.STORE = os.path.join(TMP, "broadcasts.json")
broadcast.HOME = TMP  # inbox_broadcast_*.json 이 실제 홈에 쓰이지 않게
broadcast.api = lambda path="", method="GET", data=None, timeout=12: (
    [{"id": "ev_test", "broadcast_id": BID}] if "for=" in str(path) else [])  # 이벤트 서버 없이 시험

RETIRED = ["gemini", "gemini_2", "gemini_3", "gemini_4", "gemini_5"]
BID = "bc_test_261217_08"
FAILS = []


def put(broadcast_record):
    with open(broadcast.STORE, "w", encoding="utf-8") as f:
        json.dump({"broadcasts": {BID: broadcast_record}}, f, ensure_ascii=False)


def get():
    with open(broadcast.STORE, encoding="utf-8") as f:
        return json.load(f)["broadcasts"][BID]


def base(expected=("pickle_2", "keyring_3", "gemini_3"), acks=None):
    return {
        "id": BID, "title": "시험 공지", "text": "시험 공지 전문입니다.",
        "to": "전체", "expected": list(expected), "sent_at": broadcast.now(),
        "deadline_min": 0, "acks": acks or {},
    }


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (" — " + detail if detail else ""))
    if not cond:
        FAILS.append(name)


def poll(agent, understood=""):
    return broadcast.cmd_poll(types.SimpleNamespace(agent=agent, understood=understood))


def ack(agent, understood="", action=""):
    return broadcast.cmd_ack(types.SimpleNamespace(
        id=BID, agent=agent, understood=understood, action=action))


print("== 1. 명부에서 퇴역 계정이 빠지는가")
active = broadcast._active_members()
check("명부를 읽었다", len(active) > 0, "%d명" % len(active))
check("퇴역 계정이 명부에 없다", not [r for r in RETIRED if r in active],
      "남은 것=%s" % [r for r in RETIRED if r in active])
check("현역(pickle_2)이 명부에 있다", "pickle_2" in active)
check("gemini_agent 는 현역이라 남는다", "gemini_agent" in active)

print("== 2. _state 가 expected 의 퇴역 계정을 세지 않는가")
put(base(acks={"keyring_3": {"at": "x", "understood": "y", "action": "ack"}}))
got, missing, _ = broadcast._state(get())
check("퇴역이 미확인에 없다", not [m for m in missing if m in RETIRED], "미확인=%s" % missing)
check("현역 미확인은 남는다", "pickle_2" in missing, "미확인=%s" % missing)
check("확인 집계는 keyring_3 하나", got == ["keyring_3"], "확인=%s" % got)

print("== 3. poll 은 '읽음', --understood 를 주면 '이해'로 올라가는가")
put(base())
poll("pickle_2")
check("1회차 poll 은 action=poll", get()["acks"]["pickle_2"]["action"] == "poll",
      str(get()["acks"]["pickle_2"]))
poll("pickle_2")
check("이해 없이 다시 poll 해도 poll 그대로", get()["acks"]["pickle_2"]["action"] == "poll",
      str(get()["acks"]["pickle_2"]))
poll("pickle_2", "키링3가 유경님 담당으로 합류했고 keyring_2 과거 기록은 같은 사람 이력이다")
check("이해 한 줄을 주면 action=ack 로 올라간다",
      get()["acks"]["pickle_2"]["action"] == "ack", str(get()["acks"]["pickle_2"]))
check("이해 문장이 그대로 저장된다",
      "keyring_2 과거 기록" in get()["acks"]["pickle_2"]["understood"])

print("== 4. ack 명령에서 --action 을 빼먹어도 이해를 적었으면 세는가")
put(base())
ack("keyring_3", "공지대로 하겠다")
check("--action 없이도 action=ack", get()["acks"]["keyring_3"]["action"] == "ack",
      str(get()["acks"]["keyring_3"]))
put(base())
ack("keyring_3")
check("이해도 없으면 ack 로 올리지 않는다", get()["acks"]["keyring_3"]["action"] == "",
      str(get()["acks"]["keyring_3"]))

print("== 5. 실제 최근 공지의 알림 대상에 퇴역 계정이 없는가")
with open("/home/fred9303/.hermes/registry/broadcasts.json", encoding="utf-8") as f:
    real = json.load(f)
bs = real.get("broadcasts") or {}
if bs:
    last = list(bs.values())[-1]
    _, miss, _ = broadcast._state(last)
    check("최근 공지(%s) 미확인에 퇴역 없음" % last.get("id"),
          not [m for m in miss if m in RETIRED], "미확인=%s" % miss)
    print("       최근 공지 미확인 %d명: %s" % (len(miss), miss))

print("== 5b. watch --dry-run 이 실제로 알릴 사람에 퇴역 계정을 넣지 않는가")
import os as _os  # noqa: E402
_env = dict(_os.environ)
_env["BROADCAST_REALERT_MIN"] = "0"  # 다시 알림 간격을 건너뛰고 '대상 전부'를 보여만 준다
w = subprocess.run([sys.executable, os.path.join(SCRIPTS, "broadcast.py"), "watch", "--dry-run"],
                   capture_output=True, text=True, env=_env)
try:
    plan = json.loads((w.stdout or "").strip().splitlines()[-1])
except Exception:
    plan = {}
check("dry-run 이 실행됐다", plan.get("ok") is True, (w.stdout or "")[:120])
targets = plan.get("targets") or []
check("알림 대상에 퇴역 계정 없음", not [t for t in targets if t in RETIRED], "대상=%s" % targets)
check("알림 대상이 비어 있지 않다", len(targets) > 0, "대상=%s" % targets)
print("       알림 대상 %d명: %s" % (len(targets), targets))
check("dry-run 은 아무것도 보내지 않는다", plan.get("sent") == 0, "sent=%s" % plan.get("sent"))

print("== 6. 174 검사 스크립트")
p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "verify_261215_174_ok.py")],
                   capture_output=True, text=True)
print("       " + (p.stdout or "").strip())
check("verify_261215_174_ok.py rc=0", p.returncode == 0, "rc=%d" % p.returncode)

shutil.rmtree(TMP, ignore_errors=True)
print()
if FAILS:
    print("FAIL %d건: %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("OK 전부 통과")
