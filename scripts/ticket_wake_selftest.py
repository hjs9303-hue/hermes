import sys, json, time, tempfile, os
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import ticket_wake as tw

fails = []

# 1) 빈 워커 고르기: working·human 은 제외, idle 중 오래 안 깨운 쪽
tw.worker_status = lambda a: {"a_idle": "idle", "b_working": "working",
                              "c_human": "human", "d_quiet": "quiet"}.get(a, "")
tw.holds_ticket = lambda a: a == "b_working"
pick = tw.pick_free_worker(["a_idle", "b_working", "c_human", "d_quiet"],
                           {"a_idle": 100, "d_quiet": 200})
if pick != "a_idle":
    fails.append("pick_free_worker=%r (want a_idle: 오래 안 깨운 idle)" % pick)

# 진행중 티켓을 쥔 워커는 절대 안 뽑힌다
tw.holds_ticket = lambda a: True
if tw.pick_free_worker(["a_idle", "d_quiet"], {}) is not None:
    fails.append("진행중 워커를 뽑음")
tw.holds_ticket = lambda a: False

# human/limit 만 있으면 아무도 안 뽑힌다(빈 깨우기 금지)
tw.worker_status = lambda a: "human"
if tw.pick_free_worker(["x", "y"], {}) is not None:
    fails.append("휴먼 워커를 뽑음")

# 2) frontmatter/resume 파싱
meta = tw.parse_frontmatter('---\nowner: "any"\nstatus: 대기\nresume_after: ""\n---\nbody')
if meta.get("owner") != "any" or meta.get("status") != "대기":
    fails.append("parse_frontmatter %r" % meta)
future = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(time.time() + 3600))
if not (tw.parse_iso(future) or 0) > time.time():
    fails.append("parse_iso future")
if tw.parse_iso("") is not None:
    fails.append("parse_iso empty")

# 3) scan 이 '새 티켓 없음'에서 깨우지 않는지 — 임시 QUEUE 로
tmp = tempfile.mkdtemp()
tw.QUEUE = __import__("pathlib").Path(tmp)
tw.WAIT = tw.QUEUE / "대기"
tw.PROG = tw.QUEUE / "진행중"
tw.WAIT.mkdir(parents=True)
tw.STATE = __import__("pathlib").Path(tmp) / "state.json"
tw.LOG = __import__("pathlib").Path(tmp) / "log.jsonl"
tw.STATUS_DIR = __import__("pathlib").Path(tmp) / "status"
tw.STATUS_DIR.mkdir()
tw.WAKE_RESULT_LOG = __import__("pathlib").Path(tmp) / "wake_result.log"
calls = []
tw.start_wake = lambda a, dry: calls.append(a) or True
tw.roster = lambda: ["w1", "w2"]
tw.hibernating = lambda: set()
tw.worker_status = lambda a: "idle"
tw.holds_ticket = lambda a: False

# 첫 실행 = 기준선만
tw.scan(dry=False)
if calls:
    fails.append("기준선 실행에서 깨움 %r" % calls)

# 새 티켓 하나 추가 → 한 번 깨운다
(tw.WAIT / "auto_999999-1_test.md").write_text(
    '---\nid: "999999-1"\nowner: "any"\nstatus: 대기\ntitle: "test"\n---\nbody\n', encoding="utf-8")
calls.clear()
tw.scan(dry=False)
if len(calls) != 1:
    fails.append("새 티켓 깨움 %r" % calls)

# 같은 티켓 재스캔 → 다시 안 깨운다
calls.clear()
tw.scan(dry=False)
if calls:
    fails.append("같은 티켓 재깨움 %r" % calls)

# 두 번째 새 티켓을 곧바로 추가 → 90초 가드로 같은 워커 재깨우기 안 함
(tw.WAIT / "auto_999999-2_test.md").write_text(
    '---\nid: "999999-2"\nowner: "any"\nstatus: 대기\ntitle: "t2"\n---\nbody\n', encoding="utf-8")
calls.clear()
tw.scan(dry=False)
# w1 이 방금 깨웠으면 w2 로 가야 한다
if calls and calls[0] == "w1":
    fails.append("90초 가드 무시(같은 워커 재깨움) %r" % calls)

# 진행중이 있는 담당에게 직접 배정된 티켓은 건너뛴다
tw.holds_ticket = lambda a: a == "w2"
(tw.WAIT / "auto_999999-3_test.md").write_text(
    '---\nid: "999999-3"\nowner: "w2"\nstatus: 대기\ntitle: "t3"\n---\nbody\n', encoding="utf-8")
calls.clear()
tw.scan(dry=False)
if "w2" in calls:
    fails.append("진행중 담당을 깨움 %r" % calls)

print("VERDICT", "OK" if not fails else "FAIL")
print(json.dumps({"ok": not fails, "fails": fails}, ensure_ascii=False))
sys.exit(0 if not fails else 1)
