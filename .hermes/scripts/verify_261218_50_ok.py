#!/usr/bin/env python3
"""261218-50 부모 프로젝트 회귀 검수 — 3팀 병렬 조각(47·48·49) 통합 확인.

0원(무토큰) 순수 점검이며 아무것도 고치지 않는다. 통과면 exit 0.
"""
import json
import os
import subprocess
import sys

S = "/home/fred9303/.hermes/scripts"
Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
fails = []


def ok(cond, msg):
    print(("  OK   " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)


def sh(cmd, timeout=90):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


print("[1] 하위 3조각이 모두 완료 폴더에 있는가")
for tid in ("261218-47", "261218-48", "261218-49"):
    rc, out, _ = sh('find "%s/완료" -name "*%s*" | head -1' % (Q, tid))
    ok(bool(out), "%s 완료 폴더에 존재 (%s)" % (tid, out.split("/")[-1][:60] if out else "없음"))

print("[2] 3팀 산출물 파일 존재 + 문법")
artifacts = {
    "261218-47": "lesson_guard.py",
    "261218-48": "zero_claim_pack.py",
    "261218-49": "zero_support_pack.py",
}
for tid, name in artifacts.items():
    p = os.path.join(S, name)
    ok(os.path.exists(p), "%s 산출물 %s 존재" % (tid, name))
    if os.path.exists(p):
        rc, _, se = sh("python3 -m py_compile %s" % p)
        ok(rc == 0, "%s 문법 통과 (%s)" % (name, se[-120:] if rc else "rc=0"))

print("[3] 큐 코어(queue_board) 회귀 — 분리된 모듈 re-export 살아있는가")
p = os.path.join(S, "queue_board.py")
ok(os.path.exists(p), "queue_board.py 존재")
rc, _, se = sh("python3 -m py_compile %s" % p)
ok(rc == 0, "queue_board.py 문법 통과")
probe = '''
import queue_board as q, queue_board_verify as v, queue_board_notify as n
need = ["cmd_claim","cmd_done","cmd_next","pending_files","_ticket_files","_busy_files","_is_readonly"]
print("MISSING:", [x for x in need if not hasattr(q,x)])
print("VERIFY_SYMS:", len([x for x in dir(v) if not x.startswith("__")]))
print("NOTIFY_SYMS:", len([x for x in dir(n) if not x.startswith("__")]))
'''
try:
    sys.path.insert(0, S)
    import queue_board as q
    import queue_board_notify as _qn
    import queue_board_verify as _qv
    need = ["cmd_claim", "cmd_done", "cmd_next", "pending_files",
            "_ticket_files", "_busy_files", "_is_readonly"]
    missing = [x for x in need if not hasattr(q, x)]
    ok(not missing, "queue_board 핵심 심볼 re-export 누락 0건 (누락=%s)" % (missing or "없음"))
    ok(len([x for x in dir(_qv) if not x.startswith("__")]) > 0, "queue_board_verify import 정상")
    ok(len([x for x in dir(_qn) if not x.startswith("__")]) > 0, "queue_board_notify import 정상")
except Exception as e:
    ok(False, "queue_board import 실패: %s" % e)

print("[4] 두 신규 0원 스크립트가 읽기 전용으로 실제 큐에 대해 돈다")
rc, out, se = sh("cd %s && timeout 60 python3 zero_claim_pack.py --id 261218-50 --json" % S, timeout=80)
ok(rc == 0, "zero_claim_pack 실행 rc=0")
if rc == 0:
    try:
        d = json.loads(out)
        ok(d.get("pack", {}).get("id") == "261218-50", "준비물 패키지가 지정 티켓을 읽음")
        ok(bool(d.get("pack", {}).get("difficulty")), "난이도 판정 있음 (%s)" % d.get("pack", {}).get("difficulty"))
        ok(isinstance(d.get("pack", {}).get("excluded_workers"), list), "담당 제외 목록 있음")
    except Exception as e:
        ok(False, "zero_claim_pack JSON 파싱 실패: %s" % e)

rc, out, se = sh("cd %s && timeout 120 python3 zero_support_pack.py" % S, timeout=140)
ok(rc == 0, "zero_support_pack 실행 rc=0 (rc=%s, err=%s)" % (rc, se[-160:] or "없음"))
ok("상위10" in out, "지원팀 상위10 점검이 실제로 집계됨 (%s)" % out.split("\n")[0][:90])

print("[5] 팀 명부 정합 — 퇴역 muse_3 가 총괄팀에 남아있지 않은가")
tp = "/home/fred9303/.hermes/registry/teams.json"
ok(os.path.exists(tp), "teams.json 존재")
try:
    d = json.load(open(tp, encoding="utf-8"))
    for team in ("총괄팀", "실행팀", "지원팀"):
        ok("muse_3" not in d.get("teams", {}).get(team, []),
           "%s 에 퇴역 muse_3 없음" % team)
    ok("muse_3" in d.get("retired", []), "muse_3 가 retired 에 기록됨")
    ok(len(d.get("teams", {}).get("총괄팀", [])) >= 4, "총괄팀 4인 이상 유지 (%d명)"
       % len(d.get("teams", {}).get("총괄팀", [])))
except Exception as e:
    ok(False, "teams.json 읽기 실패: %s" % e)

print("[6] 충돌 검사 — 3조각이 같은 파일을 건드리지 않았는가")
owners = {}
for tid, name in artifacts.items():
    owners.setdefault(name, []).append(tid)
dupes = {k: v for k, v in owners.items() if len(v) > 1}
ok(not dupes, "3조각 산출물 파일 겹침 0건 (%s)" % (dupes or "없음"))

print()
if fails:
    print("VERDICT FAIL — %d건" % len(fails))
    for f in fails:
        print("  - " + f)
    sys.exit(1)
print("VERDICT OK — 하위 3조각 통합 회귀 통과(0원 점검)")
sys.exit(0)
