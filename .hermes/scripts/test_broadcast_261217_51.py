# -*- coding: utf-8 -*-
"""261217-51 회귀 시험 — 규칙변경 대기 직행 · 현역 명부 · 부스터 파생명.

실제 broadcasts.json 은 건드리지 않는다(임시 파일). 261217-08 시험도 함께 돌린다.
실행: python3 ~/.hermes/scripts/test_broadcast_261217_51.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from unittest import mock

SCRIPTS = "/home/fred9303/.hermes/scripts"
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, "/home/fred9303")

import broadcast  # noqa: E402
from bridge_modules import team_roster  # noqa: E402

team_roster.ROSTER = "/home/fred9303/.hermes/registry/teams.json"
team_roster._cache.update(at=0.0, data=None)

TMP = tempfile.mkdtemp(prefix="bc26121751_")
broadcast.STORE = os.path.join(TMP, "broadcasts.json")
broadcast.HOME = TMP

RETIRED = ["gemini", "gemini_2", "gemini_3", "gemini_4", "gemini_5"]
BID = "bc_test_261217_51"
FAILS = []


def check(name, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + name + (" — " + str(detail) if detail else ""))
    if not cond:
        FAILS.append(name)


def put(rec):
    with open(broadcast.STORE, "w", encoding="utf-8") as f:
        json.dump({"broadcasts": {BID: rec}}, f, ensure_ascii=False)


def get():
    with open(broadcast.STORE, encoding="utf-8") as f:
        return json.load(f)["broadcasts"][BID]


def base(expected=("keyring_3", "pickle_2"), acks=None, to="전체"):
    return {"id": BID, "title": "시험 공지", "text": "시험 공지 전문입니다.",
            "to": to, "expected": list(expected), "sent_at": broadcast.now(),
            "deadline_min": 0, "acks": acks or {}}


TEST_EVENTS = []


def fake_api(path="", method="GET", data=None, timeout=12):
    if "for=" in str(path):
        return TEST_EVENTS
    return {"id": "ev_test"}


broadcast.api = fake_api


def poll(agent, understood=""):
    return broadcast.cmd_poll(types.SimpleNamespace(agent=agent, understood=understood))


def ack(agent, understood="", action=""):
    return broadcast.cmd_ack(types.SimpleNamespace(
        id=BID, agent=agent, understood=understood, action=action))


print("== 1. 부스터 파생명이 부모 계열로 접히는가 (team_roster.base_agent)")
cases = {
    "keyring_3_1": "keyring_3",
    "keyring_3_2": "keyring_3",
    "keyring_3-1": "keyring_3",
    "keyring_3.1": "keyring_3",
    "keyring_2_2": "keyring_2",
    "keyring_3_1_2": "keyring_3",
    "@keyring_3_1": "keyring_3",
    # 두 마디 정식 이름은 그대로
    "muse_2": "muse_2",
    "pickle_3": "pickle_3",
    "keyring_3": "keyring_3",
    # 부모가 명부에 없으면(퇴역) 그대로 둔다
    "gemini_3": "gemini_3",
    "unknown_9_1": "unknown_9_1",
}
for src, want in cases.items():
    got = team_roster.base_agent(src)
    check("base_agent(%s) = %s" % (src, want), got == want, "got=%s" % got)
check("broadcast._base_agent 도 같은 규칙", broadcast._base_agent("keyring_3_1") == "keyring_3")
check("broadcast._norm 이 부모로 접는다", broadcast._norm("keyring_3-1") == "keyring_3")

print("== 2. 이벤트 배달(visible)도 부스터 창에 부모 팀 공지를 보여 주는가")
ev_team = {"to": "실행팀", "to_members": team_roster.members("실행팀")}
check("keyring_3_1 이 실행팀 공지를 본다", team_roster.visible(ev_team, "keyring_3_1") is True)
check("keyring_3_1 이 keyring_3 앞 공지를 본다",
      team_roster.visible({"to": "keyring_3"}, "keyring_3_1") is True)
check("부스터 주소(keyring_3_1)가 실행팀 구성원으로 풀린다",
      team_roster.expand("keyring_3_1")[1] == ["keyring_3"],
      team_roster.expand("keyring_3_1"))

print("== 3. 부스터 파생명으로 남긴 확인을 부모 계열 확인으로 인정하는가")
put(base(expected=("keyring_3", "pickle_2")))
ack("keyring_3_1", "계열 공지대로 하겠다", "ack")
rec = get()["acks"]
check("부모 이름(keyring_3)으로 저장된다", "keyring_3" in rec, list(rec))
check("원래 이름을 as 로 남긴다", rec.get("keyring_3", {}).get("as") == "keyring_3_1", rec)
got, missing, _ = broadcast._state(get())
check("확인 집계에 부모가 들어간다", got == ["keyring_3"], got)
check("미확인에 부모가 없다", "keyring_3" not in missing, missing)

put(base(expected=("keyring_3", "pickle_2")))
poll("keyring_3_2")
check("poll 도 부모 이름으로 남는다", "keyring_3" in get()["acks"], list(get()["acks"]))
check("poll 은 1단계(읽음)로만 센다", get()["acks"]["keyring_3"]["action"] == "poll")

print("== 4. 확인 대상에서 퇴역 이름이 빠지고 숫자가 찰 수 있는가")
frozen = ["pickle", "pickle_4", "muse", "muse_2", "keyring", "keyring_2", "keyring_3",
          "keyring_4", "keyring_5", "pickle_3", "pickle_2", "hermes", "hermes_2",
          "queing_2", "queing"] + RETIRED   # 옛 공지의 20명 박제 명부
put(base(expected=frozen))
exp = broadcast._expected_now(get())
check("퇴역 5명이 대상에서 빠진다", not [m for m in exp if m in RETIRED], exp)
check("현역은 그대로 센다", "pickle_2" in exp and "keyring_3" in exp, exp)
print("       박제 20명 → 지금 대상 %d명: %s" % (len(exp), exp))
st = subprocess.run([sys.executable, os.path.join(SCRIPTS, "broadcast.py"), "status", "--last", "1"],
                    capture_output=True, text=True,
                    env=dict(os.environ, BROADCAST_STORE=broadcast.STORE))
check("status 는 박제 수와 지금 대상을 나눠 보여 준다",
      "expected_sent" in (st.stdout or ""), (st.stdout or "")[:80])

print("== 5. 규칙·구조 변경 감지")
check("'규칙 변경'은 규칙 변경", bool(broadcast.detect_rule_change("[공지] 규칙 변경 — 만들면 반드시 건다", "")))
check("'구조 변경'은 규칙 변경", bool(broadcast.detect_rule_change("", "편제 구조 변경 안내")))
check("약한 표지 2개도 규칙 변경", bool(broadcast.detect_rule_change("규칙: 반드시 지킬 것", "")))
check("단순 안내는 아니다", broadcast.detect_rule_change("[공지] 키링3 합류", "새 식구가 왔습니다") == [])
check("한 낱말짜리 약한 표지는 넘긴다", broadcast.detect_rule_change("점심 메뉴", "오늘 메뉴는 필수 아님") == [])

print("== 6. 규칙 변경 공지는 대기(pri=1) 티켓으로 직행하는가")
sent_args = {}


class FakeRun:
    def __init__(self, *a, **k):
        self.returncode = 0
        self.stdout = "ADDED:261217-999"
        self.stderr = ""


def fake_subprocess_run(cmd, **kw):
    sent_args["cmd"] = cmd
    return FakeRun()


with mock.patch("subprocess.run", fake_subprocess_run):
    rc = broadcast.cmd_send(types.SimpleNamespace(
        to="전체", text="앞으로 규칙 변경 공지는 말로만 돌리지 않는다.",
        title="[규칙] 새 규칙", source="pickle", status="note", deadline=30,
        required=False, type="", no_required=False, priority=None))
check("send rc=0", rc == 0)
cmd = sent_args.get("cmd") or []
check("queue_board add 를 불렀다", any("queue_board.py" in str(c) for c in cmd), cmd[:3])
check("우선순위 1", "--priority" in cmd and cmd[cmd.index("--priority") + 1] == "1", cmd)
check("적응형 문을 통과하도록 --approved", "--approved" in cmd, cmd)
new_id = [b for b in broadcast.load()["broadcasts"] if b != BID][0]
rec = broadcast.load()["broadcasts"][new_id]
check("기록에 rule_change=True", rec["rule_change"] is True, rec.get("rule_matched"))
check("기록에 티켓 번호", rec["ticket_id"] == "261217-999", rec["ticket_id"])
check("expected_sent 를 함께 남긴다", rec.get("expected_sent") == rec.get("expected"))

print("== 7. 단순 안내는 티켓을 만들지 않는가")
sent_args.clear()
with mock.patch("subprocess.run", fake_subprocess_run):
    rc = broadcast.cmd_send(types.SimpleNamespace(
        to="실행팀", text="음악앱 점검은 끝났습니다. 참고만 하세요.",
        title="[안내] 음악앱 점검 완료", source="pickle", status="note", deadline=30,
        required=False, type="", no_required=False, priority=None))
check("send rc=0", rc == 0)
check("queue_board 를 부르지 않았다", not sent_args, sent_args)
new_id = [b for b in broadcast.load()["broadcasts"] if b != BID][-1]
rec = broadcast.load()["broadcasts"][new_id]
check("rule_change=False", rec["rule_change"] is False)
check("티켓 없음", rec["ticket_id"] == "")

print("== 8. --no-required / --type note 는 감지를 덮는가")
sent_args.clear()
with mock.patch("subprocess.run", fake_subprocess_run):
    broadcast.cmd_send(types.SimpleNamespace(
        to="실행팀", text="규칙 안내 겸 참고", title="[규칙] 참고만", source="pickle",
        status="note", deadline=30, required=False, type="", no_required=True, priority=None))
check("--no-required 면 티켓을 만들지 않는다", not sent_args, sent_args)

print("== 9. prune 이 옛 공지 명부를 지금 명부로 정리하는가(멱등)")
put(base(expected=frozen, acks={"keyring_3": {"at": "x", "understood": "y", "action": "ack"}}))
broadcast.cmd_prune(types.SimpleNamespace(dry_run=False))
first = get()
check("expected 를 지금 명부로 줄였다", len(first["expected"]) == len(exp),
      "%d vs %d" % (len(first["expected"]), len(exp)))
check("박제 명부는 expected_sent 에 남는다", first["expected_sent"] == frozen)
check("버린 이름을 기록한다", set(first["pruned_dropped"]) == set(RETIRED), first["pruned_dropped"])
check("확인 기록은 건드리지 않는다", "keyring_3" in first["acks"])
broadcast.cmd_prune(types.SimpleNamespace(dry_run=False))
second = get()
check("두 번 돌려도 결과가 같다", second["expected"] == first["expected"])

print("== 10. 261217-08 회귀 시험")
p = subprocess.run([sys.executable, os.path.join(SCRIPTS, "test_broadcast_261217_08.py")],
                   capture_output=True, text=True)
print("       " + (p.stdout or "").strip().replace("\n", "\n       ")[-800:])
check("test_broadcast_261217_08.py rc=0", p.returncode == 0, "rc=%d" % p.returncode)

shutil.rmtree(TMP, ignore_errors=True)
print()
if FAILS:
    print("FAIL %d건: %s" % (len(FAILS), ", ".join(FAILS)))
    sys.exit(1)
print("OK 전부 통과")
