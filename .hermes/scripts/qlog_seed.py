#!/usr/bin/env python3
"""오늘 알아낸 경로·구조를 조사기록에 넣는다.

2026-12-14 지우님: "너가 지금 경로 다파악하면서 토큰 시간써가면서 찾아봤잖아?
이걸 다음에 작업할때 활용할 방안있어?"

그래서 그날 알게 된 것을 손으로 안 적어도 남게 한다.
- qlog 는 이미 있다. 문제는 '안 적힌다'와 '안 읽힌다'였다.
- 이 스크립트는 두 가지를 한다.
  ① 오늘 대화·작업에서 확정된 사실을 조사기록에 넣는다(add_facts)
  ② 작업을 시작할 때 관련 기록을 먼저 보여준다(lookup)

    python3 qlog_seed.py --facts          # 확정 사실 넣기
    python3 qlog_seed.py --lookup "파일 잠금"   # 시작 전 조회
    python3 qlog_seed.py --lookup-auto   # 진행중 티켓 제목으로 자동 조회
"""
import argparse
import json
import os
import re
import subprocess
import sys

S = os.path.expanduser("~/.hermes/scripts")
QLOG = os.path.join(S, "qlog.py")
Q = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"

# 오늘(2026-12-14) 확정된 사실. '경로'와 '왜 그런지'를 함께 남긴다.
FACTS = [
    dict(
        q="큐 상태를 옮기는 도구는 무엇이고 어디에 있나",
        a="hq_do.py(잡기·완료·보류·재개) · hq_hold.py(보류) · hq.py(gate·health·locks) · "
          "queue_board.py(실제 파일 이동, 3600줄) · factory_supervisor.py(2분 주기 감독관, 1450줄). "
          "모두 ~/.hermes/scripts/ 아래. 사람이 파일을 손으로 옮기면 안 된다.",
        ev="/home/fred9303/.hermes/scripts/hq_do.py,queue_board.py,factory_supervisor.py",
        tags="경로,큐,구조,상태이동"),
    dict(
        q="티켓 완료를 막는 검사는 어디에 있나",
        a="completion_five.py(일곱 줄 검사·autofill_five) → queue_board.py cmd_done/_close 의 "
          "_check_evidence_for_done·_gate_* → hq_do.py wire_gate. 2026-12-14 에 전부 '막지 않고 "
          "자동 채움'으로 바꿨다. verify_cmd 실제 실패만 남겨 막는다.",
        ev="/home/fred9303/.hermes/scripts/completion_five.py,queue_board.py",
        tags="경로,완료,게이트,검사"),
    dict(
        q="티켓 시작을 막는 조건은 무엇인가",
        a="ONE_TICKET_LIMIT(1인1티켓)·FILE_LOCKED(같은 파일 동시 수정)·FAKE_BANNED/REWORK_FROM_SELF/"
          "FAKE_SIMILAR(가짜 완료 이력)·WAITING_FOR(선행 결정)·RESUME_AFTER(다시 볼 날짜). "
          "모두 queue_board.py claim 안에 있다. 2026-12-14 에 막힌 티켓·죽은 일꾼·지난 날짜는 "
          "자동 해제하도록 고쳤다.",
        ev="/home/fred9303/.hermes/scripts/queue_board.py",
        tags="경로,시작,claim,차단"),
    dict(
        q="일꾼이 일을 못 받는 교착은 어떻게 생기나",
        a="'활동 없음'으로 human 처리되면 일을 안 주고, 일을 안 주니 다시 움직이지 않아 영원히 human 이 된다. "
          "또 working 인데 쥔 티켓이 없으면 감독관이 바쁘다고 보고 일을 안 준다. "
          "state_heal.py 가 10분마다 이 둘을 idle 로 되돌린다(한도초과·지시 휴면은 제외).",
        ev="/home/fred9303/.hermes/scripts/state_heal.py",
        tags="교착,감독관,상태,자가치유"),
    dict(
        q="만든 스크립트가 실제로 도는지 어떻게 확인하나",
        a="wire_check.py --name <파일> → wired: true 여야 끝난 것이다. 다섯 중 하나를 붙여야 한다: "
          "① systemd 타이머/서비스 ② crontab ③ 다른 스크립트가 호출 ④ import ⑤ 지침·공유문서 안내. "
          "2026-12-14 실측 749개 중 277개가 고아였다.",
        ev="/home/fred9303/.hermes/scripts/wire_check.py",
        tags="경로,검사,고아,배선"),
    dict(
        q="브리지로 NAS 서버에 명령을 보내는 법",
        a="~/workspace/nas.py 하나만 쓴다. run(명령)·runf(파일올려 실행)·put(파일만)·check(문법+회귀+화면). "
          "주소는 nas.py 상단 URL 상수(2026-12-14 현재 https://musewave.tail62e386.ts.net/exec). "
          "502 가 잦으니 40초 쉬었다 재시도. exec 60초 컷이라 긴 작업은 백그라운드.",
        ev="/home/hatch/workspace/nas.py",
        tags="경로,브리지,nas,재시도"),
    dict(
        q="팀 알림을 보내는 올바른 방법은",
        a="notify_ev.py 를 쓴다. http://127.0.0.1:8090/events 에 직접 POST 하면 401 이다(토큰 필요). "
          "broadcast.py send 로 팀 전체 공지 + 수신 확인까지. checkin.py --agent <이름> 이 회차 시작에 "
          "공지를 읽고 ack 를 남긴다.",
        ev="/home/fred9303/.hermes/scripts/notify_ev.py,broadcast.py,checkin.py",
        tags="경로,알림,공지,401"),
    dict(
        q="조사기록(qlog)은 어떻게 쓰고 왜 재사용이 안 됐나",
        a="qlog.py find/add/stats/related. SQLite FTS5 trigram. 티켓 완료 시 qlog_hook.py 가 자동 적재하고 "
          "qlog-sync.timer 가 30분마다 백필. 재사용률이 12%로 낮은 이유는 '조회를 안 해서'였다 — "
          "회차 시작 checkin.py 가 진행중 티켓 제목으로 자동 조회하도록 붙였다.",
        ev="/home/fred9303/.hermes/scripts/qlog.py,qlog_hook.py",
        tags="경로,조사기록,qlog,재사용"),
    dict(
        q="티켓 폴더 구조와 완료 기록 규칙",
        a="백로그_큐/{대기,진행중/<일꾼>,보류,완료,취소,제안함}. 진행 기록은 원인·과정·결과·확인 방법·"
          "다시 쓸 것·실패 모양·증거 자리 일곱 줄. 2026-12-14 부터 빠져도 자동 채움(autofill_five)이라 "
          "완료를 막지 않는다.",
        ev="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐",
        tags="경로,티켓,구조,기록"),
    dict(
        q="이름(id)을 맞바꾸면 어디를 고쳐야 하나",
        a="① 진행중 폴더 ② owner/claimed_by ③ worker_status/<id>.json ④ queue_state.json ⑤ "
          "크론 제목·본문(--who) ⑥ registry/teams.json 별칭. 크론 id·파일 경로는 런타임 식별자라 두고 "
          "제목과 --who 만 바꾼다. 숫자를 지우는 정규화는 금지(keyring ≠ keyring_2).",
        ev="/home/hatch/workspace/AGENTS.md",
        tags="경로,이름,편제,주의"),
]


def sh(cmd, timeout=40):
    try:
        r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return "ERR %s" % e


def add_facts():
    added = 0
    for f in FACTS:
        out = sh("python3 %s add --q %s --a %s --ev %s --tags %s --agent keyring_2 --source seed"
                 % (QLOG, _q(f["q"]), _q(f["a"]), _q(f["ev"]), _q(f["tags"])))
        try:
            j = json.loads(out.strip().splitlines()[-1]) if out.strip() else {}
        except Exception:
            j = {}
        if j.get("ok"):
            added += 1
            print("  + %s" % f["q"][:50])
        else:
            print("  ? %s → %s" % (f["q"][:40], out.strip()[:120]))
    print("넣음 %d / %d" % (added, len(FACTS)))
    return added


def _q(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def lookup(words, limit=3):
    out = sh("python3 %s find %s --limit %d" % (QLOG, _q(words), limit))
    try:
        j = json.loads(out[out.find("{"):])
    except Exception:
        print(out[:400])
        return []
    hits = j.get("hits") or []
    if not hits:
        return []
    print("이미 조사한 것 %d건 (다시 찾지 말고 여기서 시작):" % len(hits))
    for h in hits[:limit]:
        # qlog 의 실제 필드명은 question/answer/evidence 다
        qq = str(h.get("question") or h.get("q") or "")[:90]
        aa = str(h.get("answer") or h.get("a") or "").replace("\n", " ")
        ev = str(h.get("evidence") or h.get("ev") or "")
        st = str(h.get("status") or "")
        print("  · %s  [%s · %s회 씀]" % (qq, st, h.get("uses", 0)))
        print("    → %s" % aa[:260])
        if ev:
            print("    근거: %s" % ev[:140])
    return hits


def lookup_auto():
    """지금 쥔 티켓 제목으로 관련 조사기록을 먼저 보여준다."""
    who = os.environ.get("KEYRING_WHO", "keyring_2")
    titles = []
    # 폴더 이름이 아니라 owner/claimed_by 로 찾는다(다른 일꾼 폴더에 있어도 내 것일 수 있다)
    for root, _dirs, files in os.walk(os.path.join(Q, "진행중")):
        for f in files:
            if not f.endswith(".md") or ".bak" in f:
                continue
            path = os.path.join(root, f)
            try:
                head = open(path, encoding="utf-8", errors="ignore").read()[:1200]
            except OSError:
                continue
            m = re.search(r'(?mi)^(?:owner|claimed_by):\s*"?([A-Za-z0-9_]+)"?', head)
            if m and m.group(1).strip() == who:
                titles.append(re.sub(r"^auto_\d+-\d+_", "", f[:-3]).replace("_", " ")[:60])
    if not titles:
        print("쥔 티켓 없음 — 대신 최근에 정리한 구조 기록을 보여줍니다")
        lookup("큐 구조 경로 완료 시작", limit=2)
        return
    for t in titles[:1]:
        print("=== '%s' 관련 기록 ===" % t)
        lookup(t, limit=3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--facts", action="store_true")
    ap.add_argument("--lookup", default="")
    ap.add_argument("--lookup-auto", action="store_true")
    a = ap.parse_args()
    if a.facts:
        add_facts()
    if a.lookup:
        lookup(a.lookup)
    if a.lookup_auto:
        lookup_auto()
    if not (a.facts or a.lookup or a.lookup_auto):
        ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
