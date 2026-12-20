#!/usr/bin/env python3
"""261217-59 회귀 시험 — 피클1(pickle) 깨우기 게이트.

- 내부 교통정리 이벤트(퇴역 이름 회수·로그 합류·상황판 검토·가짜 완료·반납 등)는
  피클1을 깨우지 않고 총괄팀(muse)로 라우팅된다.
- '지우님 결재/진짜 비상' 이벤트만 피클1 깨우기를 통과한다.
- ticket_wake 는 피클1을 일반 owner=any 티켓으로 깨우지 않고,
  결재/비상 티켓일 때만 30분 간격으로 깨운다.
- wake_subscriber.route() 가 피클1 채널을 게이트/라우팅한다.
임시 폴더에서만 돈다(운영 대기열·상태 안 건드림).
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import pickle1_wake_gate as g
import ticket_wake as tw
import wake_subscriber as ws

fails = []


def check(name, cond, detail=""):
    print(("OK   " if cond else "FAIL ") + name + ((" — " + str(detail)) if (detail and not cond) else ""))
    if not cond:
        fails.append(name)


print("== 1. 게이트 단위 — 내부 교통정리는 피클1을 깨우지 않는다")
internal_cases = [
    {"source": "queue_board", "to": "pickle", "task": "[261218-46] 2번째 대기 반납 — 담당 풀기", "summary": "대기로 돌아왔습니다"},
    {"source": "queue_auto_verify", "to": "pickle", "task": "[261217-80] 가짜 완료 감지 → 대기/ 복귀", "summary": "검증 실패"},
    {"source": "muse", "to": "pickle", "task": "퇴역 이름 회수 정리", "summary": "명부에서 퇴역 이름을 회수했습니다"},
    {"source": "hermes_2", "to": "pickle", "task": "로그 합류 작업", "summary": "오늘 로그를 한 파일로 합쳤습니다"},
    {"source": "muse_2", "to": "pickle", "task": "상황판 정기 검토", "summary": "상황판 검토 결과입니다"},
    {"source": "queue_board", "to": "pickle", "task": "[261217-9969] 3회 반납 초과 — 보류/ 격리", "summary": "피클 확인 후 재개·취소를 결정해 주세요."},
    {"source": "hermes", "to": "pickle", "task": "투자 1분 브리프(아침)", "summary": "시장 온도 요약"},
]
for c in internal_cases:
    d = g.decide_wake(c, "pickle")
    want_route = None if "브리프" in c["task"] else "muse"
    check("비결재 이벤트 차단: " + c["task"][:34], d["allow"] is False and d["route"] == want_route, d)

print("== 2. 게이트 단위 — '지우님 결재/진짜 비상'만 통과")
allow_cases = [
    {"source": "jiwoo", "to": "pickle", "task": "지우님 결재 요청: 261218-99 예산 승인 건", "summary": "결재 부탁드립니다"},
    {"source": "muse", "to": "pickle", "task": "지우님 승인 #36357 집행 확인", "summary": "지우님 승인 건입니다"},
    {"source": "bridge", "to": "pickle", "task": "진짜 비상: 브리지 장애 복구 필요", "summary": "서비스 중단 상태"},
    {"source": "ops", "to": "pickle", "task": "긴급 복구 요청", "summary": "데이터 손실 우려"},
]
for c in allow_cases:
    d = g.decide_wake(c, "pickle")
    check("결재·비상 통과: " + c["task"][:34], d["allow"] is True, d)

check("피클1 아닌 이름은 그대로 통과", g.decide_wake({"summary": "아무 이벤트"}, "muse")["allow"] is True)
check("약한 '긴급' 단어만으로는 통과 못 함",
      g.decide_wake({"summary": "[긴급] 상황판 정기 검토 확인 부탁"}, "pickle")["allow"] is False)
check("ticket_allows_pickle1: 지우님 승인 True", g.ticket_allows_pickle1("피클1(지우님 승인 #36357) 협업 감시") is True)
check("ticket_allows_pickle1: 일반 티켓 False", g.ticket_allows_pickle1("owner any 가짜 완료 감지 반납") is False)

print("== 3. wake_subscriber.route() — 피클1 채널 게이트·총괄팀 라우팅")
who, why = ws.route("pickle", {"source": "queue_auto_verify", "task": "가짜 완료 감지", "summary": "검증 실패"})
check("피클1+내부 교통정리 → muse 로 넘김", who == "muse" and why.startswith("gate->muse"), (who, why))
who, why = ws.route("pickle", {"source": "hermes", "task": "투자 1분 브리프", "summary": "요약"})
check("피클1+단순 공지 → 깨우지 않음(None)", who is None, (who, why))
who, why = ws.route("pickle", {"source": "jiwoo", "task": "지우님 결재 요청", "summary": "승인 건"})
check("피클1+지우님 결재 → 피클1로 통과", who == "pickle" and why == "ok", (who, why))
who, why = ws.route("pickle", {"source": "ops", "task": "진짜 비상: 서비스 중단", "summary": "복구 필요"})
check("피클1+진짜 비상 → 피클1로 통과", who == "pickle" and why == "ok", (who, why))
who, why = ws.route("총괄팀", {"source": "pickle", "task": "지시"})
check("팀 이름 채널(총괄팀)은 깨우지 않음", who is None, (who, why))
who, why = ws.route("muse", {"source": "muse_2", "task": "호출"})
check("다른 일꾼(muse)은 그대로", who == "muse" and why == "ok", (who, why))

print("== 4. ticket_wake — 피클1은 일반 티켓으로 깨우지 않는다(30분 간격)")
tmp = tempfile.mkdtemp(prefix="p1gate_")
tw.QUEUE = Path(tmp)
tw.WAIT = tw.QUEUE / "대기"
tw.PROG = tw.QUEUE / "진행중"
tw.WAIT.mkdir(parents=True)
tw.STATE = Path(tmp) / "state.json"
tw.LOG = Path(tmp) / "log.jsonl"
tw.STATUS_DIR = Path(tmp) / "status"
tw.STATUS_DIR.mkdir()
tw.WAKE_RESULT_LOG = Path(tmp) / "wake_result.log"
tw.worker_status = lambda a: "idle"
tw.holds_ticket = lambda a: False

# 일반(내부 교통정리) 티켓
(tw.WAIT / "auto_999999-9_normal.md").write_text(
    '---\nid: "999999-9"\nowner: "any"\nstatus: 대기\ntitle: "가짜 완료 감지 반납 정리"\n---\n본문\n', encoding="utf-8")
t_normal = {"file": "auto_999999-9_normal.md", "id": "999999-9", "owner": "any", "title": "가짜 완료 감지 반납 정리"}
pick = tw.pick_free_worker(["pickle", "w2"], {}, ticket=t_normal)
check("일반 owner=any 티켓: 피클1은 후보에서 빠지고 w2 선택", pick == "w2", pick)

# 결재 티켓
(tw.WAIT / "auto_999999-10_approval.md").write_text(
    '---\nid: "999999-10"\nowner: "any"\nstatus: 대기\ntitle: "[결재] 지우님 승인 요청 건"\n---\n본문\n', encoding="utf-8")
t_appr = {"file": "auto_999999-10_approval.md", "id": "999999-10", "owner": "any", "title": "[결재] 지우님 승인 요청 건"}
pick = tw.pick_free_worker(["pickle", "w2"], {}, ticket=t_appr)
check("지우님 결재 티켓: 피클1이 선택된다", pick == "pickle", pick)

# 결재 티켓이라도 30분(1800초) 간격 전이면 다시 안 깨운다
pick = tw.pick_free_worker(["pickle", "w2"], {"pickle": time.time() - 600, "w2": time.time() - 100}, ticket=t_appr)
check("결재 티켓+최근 10분 내 깨움 → 30분 간격 가드로 w2", pick == "w2", pick)
pick = tw.pick_free_worker(["pickle", "w2"], {"pickle": time.time() - 1900, "w2": time.time() - 10}, ticket=t_appr)
check("결재 티켓+31분 전 깨움 → 다시 피클1", pick == "pickle", pick)

# 직접 배정(owner=pickle) 일반 티켓도 _can_take 가 막는다
check("_can_take(pickle, 일반 티켓) False", tw._can_take("pickle", t_normal) is False)
check("_can_take(pickle, 결재 티켓) True", tw._can_take("pickle", t_appr) is True)

print("VERDICT", "OK" if not fails else "FAIL:" + ",".join(fails))
print(json.dumps({"ok": not fails, "fails": fails}, ensure_ascii=False))
sys.exit(0 if not fails else 1)
