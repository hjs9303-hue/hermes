#!/usr/bin/env python3
"""261221-408 검증: done_exit_hard_gate 시험 자리 알림 차단."""
import importlib, json, os, sys, tempfile, pathlib, types

S = "/home/fred9303/.hermes/scripts"
sys.path.insert(0, S)
import done_exit_hard_gate as g

ok = True
def chk(name, cond, extra=""):
    global ok
    print(("OK  " if cond else "FAIL"), name, extra)
    if not cond:
        ok = False

# 알림 호출을 가로채 센다
calls = []
orig_notify = g._notify_total_team
g._notify_total_team = lambda msg: calls.append(msg)

T = pathlib.Path(tempfile.mkdtemp())
sp = T / "state.json"
bl = T / "bypass.jsonl"

args = types.SimpleNamespace(id="261221-9999", who="x", force=True, reason="시험", files="", verify_cmd="")
# 1) 시험 자리(임시 state/bypass) 로 force 두 번 → 알림 0
for _ in range(2):
    r = g.check_exit_hard_gate(args, None, {}, bypass_log=bl, state_path=sp)
chk("시험(임시 state) force 2회 → 알림 0", len(calls) == 0, str(len(calls)))
st = json.loads(sp.read_text(encoding="utf-8"))
chk("시험 누적은 센다(force_bypass=2)", st.get("force_bypass") == 2, str(st))

# 2) 기본 state/bypass 그대로지만 ticket_path 가 /tmp(큐 밖) → 알림 0
calls.clear()
tmp_t = T / "진행중" / "시험티켓.md"
tmp_t.parent.mkdir(parents=True, exist_ok=True)
tmp_t.write_text("x", encoding="utf-8")
# 기본 경로는 실제 파일이니 건드리지 않도록 _notify_allowed 만 단독 확인 + 실제 state 백업 효과 피해서 임시 state·ticket_path 시험
chk("_ticket_in_queue(/tmp) False", g._ticket_in_queue(tmp_t) is False)
chk("_ticket_in_queue(백로그_큐) True",
    g._ticket_in_queue(pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐/진행중/keyring_2/x.md")) is True)
chk("_notify_allowed 기본state+tmp티켓 False",
    g._notify_allowed(g.STATE_PATH, g.BYPASS_LOG, tmp_t) is False)
chk("_notify_allowed 기본state+큐티켓 True",
    g._notify_allowed(g.STATE_PATH, g.BYPASS_LOG,
                      pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐/진행중/keyring_2/x.md")) is True)
chk("_notify_allowed 시험 state False", g._notify_allowed(sp, bl, None) is False)
os.environ[g.NO_NOTIFY_ENV] = "1"
chk("NO_NOTIFY env 로 강제 차단", g._notify_allowed(g.STATE_PATH, g.BYPASS_LOG, None) is False)
del os.environ[g.NO_NOTIFY_ENV]

# 3) 시험 자리(임시 state+bypass) 로 force 두 번 + ticket_path=tmp → 알림 0, skipped 로그 기록
before = 0
try:
    before = len(g.SKIPPED_LOG.read_text(encoding="utf-8").splitlines())
except Exception:
    pass
calls.clear()
sp2 = T / "state2.json"; bl2 = T / "bypass2.jsonl"
for _ in range(2):
    g.check_exit_hard_gate(args, tmp_t, {}, bypass_log=bl2, state_path=sp2)
chk("시험(ticket_path tmp) force 2회 → 알림 0", len(calls) == 0, str(len(calls)))
after = len(g.SKIPPED_LOG.read_text(encoding="utf-8").splitlines())
chk("skipped 로그 +1 이상", after - before >= 1, "%s→%s" % (before, after))

# 4) 완료 규칙 그대로: 실제 py_compile 실패는 차단
bad = T / "bad.py"; bad.write_text("def x(:\n", encoding="utf-8")
args2 = types.SimpleNamespace(id="261221-9998", who="x", force=False, reason="", files=str(bad), verify_cmd="")
okg, msgs = g.check_exit_hard_gate(args2, tmp_t, {}, bypass_log=bl2, state_path=sp2)
chk("문법 실패 여전히 차단", okg is False and any("py_compile" in m for m in msgs), str(msgs)[:120])

good = T / "good.py"; good.write_text("x = 1\n", encoding="utf-8")
args3 = types.SimpleNamespace(id="261221-9997", who="x", force=False, reason="", files=str(good), verify_cmd="")
okg, msgs = g.check_exit_hard_gate(args3, tmp_t, {}, bypass_log=bl2, state_path=sp2)
chk("문법 통과는 통과", okg is True, str(msgs)[:120])

g._notify_total_team = orig_notify
print("VERDICT", "OK" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
