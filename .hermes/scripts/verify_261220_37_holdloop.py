#!/usr/bin/env python3
"""261220-37 검증 — hold_loop.py 쪼개기 세 결함 수정 확인(합성 폴더, 실제 큐 안 건드림)."""
import importlib.util, os, sys, tempfile, shutil, types

SRC = os.path.expanduser("~/workspace/kr2_dash/hold_loop.py")
tmp = tempfile.mkdtemp(prefix="hl37_")
for d in ("보류", "대기", "완료", "취소", "진행중"):
    os.makedirs(os.path.join(tmp, d), exist_ok=True)
os.environ["HQ_QUEUE_ROOT"] = tmp

spec = importlib.util.spec_from_file_location("hold_loop", SRC)
hl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hl)
hl.Q = tmp
hl.STATE = os.path.join(tmp, "state.json")
hl.HIST = os.path.join(tmp, "hist.jsonl")

def mk(parent_id, body):
    p = os.path.join(tmp, "보류", parent_id + ".md")
    open(p, "w", encoding="utf-8").write("---\nid: \"%s\"\nreturn_count: 4\nblocked_reason: \"반납 반복\"\nresume_after: 2026-12-25\n---\n%s" % (parent_id, body))
    return {"path": p, "name": parent_id + ".md", "text": open(p, encoding="utf-8").read(), "meta": {"id": parent_id, "return_count": "4"}}

results = {}

# 1) '할 일' 절 없는 부모 → 단계 0, 쪼개지 않고 종료
r1 = mk("T1", "\n## 목적\n- 목적: 지시만으로 끝나지 않게 티켓으로 남긴다.\n- 완료 검증: 화면 확인과 증거.\n- 참고할 유사: 261218-56\n- 옛 기록: 같은 티켓이 두 폴더에\n")
steps1 = hl.steps_of(r1["text"])
d1 = hl.do_split(r1, apply_=False)
results["no_todo_section"] = (len(steps1), d1["action"], d1["why"])
assert len(steps1) == 0 and d1["action"] == "cancel" and "쪼갤 단계가 없어" in d1["why"]

# 2) 이미 자식 있는 부모 → skipped, 발주 0
r2 = mk("T2", "\n## 할 일\n- 첫째 단계 작업을 한다\n- 둘째 단계 작업을 한다\n")
open(os.path.join(tmp, "대기", "T2-s1_자식.md"), "w", encoding="utf-8").write("---\nid: \"T2-s1\"\n---\n")
assert hl.children_exist("T2") is True
created2 = []
hl.add_child = lambda cid, title, body: (created2.append(cid) or True, "대기 티켓 생성")
d2 = hl.do_split(r2, apply_=True)
results["already_children"] = (d2["action"], len(created2))
assert d2["action"] == "skipped" and len(created2) == 0

# 3) 중간 실패 → 만든 자식 취소(되돌림), 부모 파일 그대로
r3 = mk("T3", "\n## 할 일\n- 첫째 단계 작업을 한다\n- 둘째 단계 작업을 한다\n- 셋째 단계 작업을 한다\n")
calls = {"add": [], "cancel": []}
def fake_add(cid, title, body):
    calls["add"].append(cid)
    if len(calls["add"]) == 2:
        return False, "중복 ID 차단: 이미 있는 이름"
    return True, "대기 티켓 생성"
def fake_qb(*args):
    if args and args[0] == "cancel":
        i = args.index("--id") + 1
        calls["cancel"].append(args[i])
        return 0, "취소됨"
    return 0, ""
hl.add_child = fake_add
hl._qb = fake_qb
before = open(r3["path"], encoding="utf-8").read()
d3 = hl.do_split(r3, apply_=True)
after = open(r3["path"], encoding="utf-8").read()
leftover = [f for f in os.listdir(os.path.join(tmp, "대기")) if f.startswith("T3-s")]
results["mid_fail_rollback"] = (d3["action"], calls["cancel"], len(leftover))
assert calls["cancel"] == ["T3-s1"] and before == after and len(leftover) == 0

# 4) 큐 잠금(BOARD_BUSY) → deferred, 알림 안 울림
r4 = mk("T4", "\n## 할 일\n- 첫째 단계 작업을 한다\n- 둘째 단계 작업을 한다\n")
hl.add_child = lambda cid, title, body: (False, "BOARD_BUSY:add: 다른 작업이 큐를 잠그고 있습니다. 잠시 뒤 다시 시도하세요.")
d4 = hl.do_split(r4, apply_=True)
results["lock_deferred"] = (d4["action"], d4["why"])
assert d4["action"] == "deferred"

# 5) 메타 줄 제외(할 일 절 안에 섞였을 때)
r5 = mk("T5", "\n## 할 일\n- 목적: 이런저런 목적 설명입니다\n- **참고할 유사 완료 티켓**: 261218-56\n- 실제로 고칠 단계 하나\n- 실제로 고칠 단계 둘\n")
s5 = hl.steps_of(r5["text"])
results["meta_skip"] = s5
assert len(s5) == 2 and all(not x.startswith(("목적", "**참고할")) for x in s5)

# 6) 이벤트 억제: deferred/skipped 는 post_event 안 부름
sent = []
hl.post_event = lambda *a, **k: sent.append(a)
hl.classify = lambda r: ("split", "반납 4회")
hl.holds = lambda: [r2]
hl.metrics = lambda rows: {"holds": len(rows)}
os.chdir(tmp)
sys.argv = ["hold_loop.py", "--apply", "--limit", "3"]
class A: pass
# main() 은 argparse 로 sys.argv 를 읽는다 — skipped 부모만 있으면 done=[], 이벤트 0
rc = hl.main()
results["skipped_event_count"] = len(sent)
assert len(sent) == 0

# CLI 문법/도움말
print("RESULTS", results)
print("VERDICT OK")
shutil.rmtree(tmp)
