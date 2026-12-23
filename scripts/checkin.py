#!/usr/bin/env python3
"""모든 에이전트 공통 회차 시작 진입점.

    python3 ~/.hermes/scripts/checkin.py --agent keyring_2

한 번 부르면 이 순서로 처리한다:
  1) 내 앞 공지를 읽고 '읽음'을 자동 기록 (broadcast.py poll)
  2) 읽은 공지마다 '이해 확인' 한 줄을 남기라고 안내 (자동 ack 는 하지 않는다 —
     이해는 읽은 사람이 써야 의미가 있다)
  3) 내 진행중 티켓 / 다음 티켓 / 대기·진행중 수 / 서버 상태를 한 화면에 보여준다

routine.py 는 keyring_2 전용이라 다른 에이전트가 못 쓴다. 이 파일은 이름을 받는다.
"""
import argparse
import json
import os
import subprocess
import sys

HOME = os.path.expanduser("~")
SCRIPTS = os.path.join(HOME, ".hermes", "scripts")
QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"


def sh(cmd, timeout=25):
    try:
        r = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return "  (실행 실패: %s)" % str(e)[:60]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True)
    ap.add_argument("--quiet", action="store_true", help="공지 확인만 하고 화면은 간단히")
    ap.add_argument("--understood", default="", help="읽은 공지에 남길 이해 한 줄(비우면 읽음만)")
    a = ap.parse_args()
    me = a.agent

    print("### 내 앞 공지")
    raw = sh("python3 %s/broadcast.py poll --agent %s%s" % (
        SCRIPTS, me,
        (" --understood " + json.dumps(a.understood, ensure_ascii=False)) if a.understood else ""))
    items = []
    try:
        d = json.loads(raw.strip().splitlines()[-1])
        items = d.get("items") or []
        print("  새 공지 %d건" % d.get("acked", 0))
    except Exception:
        print("  (공지 확인 실패)")
    for it in items:
        print("  - [%s] %s" % (it["broadcast_id"], it.get("title") or (it.get("text") or "")[:50]))
        # 261215-174: 140자로 잘라 보여 주면 '읽었다'가 아니라 '엿봤다'가 된다. 전문을 보여 준다.
        for _line in (it.get("text") or "").splitlines():
            print("      %s" % _line)
        if a.understood:
            print("      이해 확인 남김(2단계): %s" % a.understood[:100])
        else:
            print("      이해 확인: python3 %s/broadcast.py ack --id %s --agent %s --action ack --understood \"한 줄\""
                  % (SCRIPTS, it["broadcast_id"], me))
    if items and not a.understood:
        print("  (전문을 읽었으면 checkin.py --agent %s --understood \"무엇을 어떻게\" 로 다시 부르세요"
              " — 이미 '읽음'으로 남은 공지도 그 한 줄로 '이해 확인'으로 올라갑니다)" % me)

    if a.quiet:
        return 0

    # 261214-212: 쪽지함(inbox) 읽기를 '지침 글'이 아니라 실제 호출로 넣는다.
    # inbox_mod 는 이벤트를 에이전트별 파일로 배달한다. 아무도 안 읽으면 쌓이기만 한다.
    print("### 내 쪽지 (inbox)")
    _ib = sh("python3 %s/inbox.py %s --peek 5" % (SCRIPTS, me), timeout=25).strip()
    print("  " + _ib.replace("\n", "\n  ") if _ib else "  (쪽지 확인 실패)")

    # 261214-214: 깨울 유닛이 없어 '요청만 남긴' 긴급 쪽지를 조용히 묻지 않는다.
    _wp = os.path.expanduser("~/.hermes/state/wake_pending/%s.json" % me)
    try:
        _rows = json.load(open(_wp, encoding="utf-8")) if os.path.exists(_wp) else []
    except Exception:
        _rows = []
    if _rows:
        print("### 못 깨운 긴급 쪽지 %d건 (깨울 유닛 없음)" % len(_rows))
        for _r in _rows[-5:]:
            print("  ‼ %s %s" % (_r.get("id", ""), (_r.get("summary") or "")[:90]))

    # 261215-04: 내가 보낸 쪽지 중 아무도 안 읽은 것을 회차 시작에 보여준다.
    print("### 내가 보낸 쪽지 — 아무도 안 읽은 것")
    _rr = sh("python3 %s/inbox_report.py --mine %s --limit 5 2>&1" % (SCRIPTS, me), timeout=40)
    print("  " + _rr.strip().replace("\n", "\n  ") if _rr.strip() else "  (없음)")

    print("### 내 진행중")
    out = sh("find %s/진행중 -maxdepth 2 -name '*.md' 2>/dev/null | while read f; do "
             "grep -q 'owner: *\"%s\"' \"$f\" && echo \"  $(basename $f)\"; done" % (QUEUE, me))
    print(out.rstrip() or "  (없음)")

    print("### 대기 중 내 것 (최대 3)")
    out = sh("n=0; for f in %s/대기/*.md; do [ -e \"$f\" ] || continue; "
             "if grep -qE 'owner: *\"(%s|any)\"' \"$f\"; then echo \"  $(basename $f)\"; "
             "n=$((n+1)); [ $n -ge 3 ] && break; fi; done" % (QUEUE, me))
    print(out.rstrip() or "  (없음)")

    # 2026-12-14 지우님: "경로 다파악하면서 토큰 시간 써가면서 찾아봤잖아?
    # 이걸 다음에 작업할 때 활용할 방안 있어?" → 회차 시작에 자동으로 먼저 보여준다.
    print("### 관련 조사기록 (이미 알아낸 것 — 다시 찾지 말고 여기서 시작)")
    _q = sh("python3 %s/qlog_seed.py --lookup-auto 2>&1" % SCRIPTS, timeout=40)
    print("  " + _q.strip().replace("\n", "\n  ") if _q.strip() else "  (없음)")

    print("### 상태")
    print("  " + sh("curl -s -o /dev/null -w 'healthz %{http_code}' -m 6 http://127.0.0.1:8082/healthz").strip())
    print("  " + sh("echo \"대기 $(ls %s/대기/*.md 2>/dev/null | wc -l) / 진행중 $(find %s/진행중 -name '*.md' 2>/dev/null | wc -l)\""
                    % (QUEUE, QUEUE)).strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
