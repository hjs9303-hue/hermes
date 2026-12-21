#!/usr/bin/env python3
"""agent_wake_run.py — 깨운 에이전트가 실제로 뭘 했는지 한 줄로 남긴다.

2026-12-15 지우님: "일을 안하고있는데 이걸로 깨웠는데 반응없으면 휴먼이야?"
→ 유닛 기동 성공만으로는 '휴먼'과 '빈손'과 '일함'이 구분되지 않는다.
   auto_work.py --json 결과를 읽어 세 갈래로 갈라 로그에 남긴다.

  usage: agent_wake_run.py <에이전트이름>
  로그:  ~/.hermes/state/agent_wake_result.log
"""
import json
import os
import subprocess
import sys
import time

SCRIPTS = os.path.expanduser("~/.hermes/scripts")
LOG = os.path.expanduser("~/.hermes/state/agent_wake_result.log")


def _status_of(agent):
    p = os.path.expanduser("~/.hermes/worker_status/%s.json" % agent)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _log(agent, verdict, detail):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s\t%s\t%s\t%s\n" % (
                time.strftime("%Y-%m-%dT%H:%M:%S%z"), agent, verdict,
                str(detail).replace("\t", " ").replace("\n", " ")[:220]))
    except Exception:
        pass


def main():
    if len(sys.argv) < 2:
        print("usage: agent_wake_run.py <agent>")
        return 2
    if sys.argv[1] in ("-h", "--help"):
        print("사용법: agent_wake_run.py <에이전트이름>")
        return 0
    if sys.argv[1].startswith("-"):
        print("사용법: agent_wake_run.py <에이전트이름>")
        return 2
    agent = sys.argv[1]
    # 261221-N100-SVC-BOOSTER: 부스터 가족 3슬롯 45초 시차 (BOOSTER_3SLOT_V1=0 이면 OFF)
    try:
        sys.path.insert(0, SCRIPTS)
        import booster_control as _bc
        if _bc.is_booster_worker(agent) and _bc.BOOSTER_3SLOT_V1:
            _d = _bc.stagger_delay(agent)
            if _d > 0:
                time.sleep(min(_d, 90))
            _bc.stagger_mark(agent)
    except Exception:
        pass
    # 2026-12-17: 선작업 전용 레인은 본티켓을 집지 않는다(auto_work 선점 차단).
    if agent in ("openrouter_team",):  # 261218 지우님 지시: nvidia_team 본티켓 허용
        _log(agent, "선작업전용", "본티켓 선점 금지, 선작업 레인으로만 운용")
        print("선작업전용")
        return 0
    if agent.startswith("gemini_auto"):
        try:
            _q = json.load(open(os.path.expanduser("~/.hermes/state/gemini_quota_until.json"), encoding="utf-8"))
            if float(_q.get("until", 0)) > time.time():
                _log(agent, "쿼터소진", "gemini 쿼터 기록이 미래라 본티켓 선점 건너뜀")
                print("쿼터소진")
                return 0
        except Exception:
            pass

    # 1) 실행 전 상태 — 휴먼(하드락)인지 먼저 본다
    before = _status_of(agent)
    bstat = (before.get("status") or "").lower()
    bnote = before.get("note") or ""

    r = subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "auto_work.py"),
         "--agent", agent, "--apply", "--json"],
        capture_output=True, text=True, timeout=1100,
        env=dict(os.environ, HERMES_AGENT_NAME=agent),
    )
    raw = (r.stdout or "").strip()
    data = None
    for line in reversed(raw.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                data = json.loads(line)
                break
            except Exception:
                continue

    after = _status_of(agent)
    astat = (after.get("status") or "").lower()
    anote = after.get("note") or ""

    if data is None:
        _log(agent, "판정불가", "auto_work 출력 파싱 실패 rc=%d %s" % (r.returncode, (r.stderr or "")[:120]))
        print("판정불가")
        return 0

    heal = data.get("heal") or {}
    held = data.get("held") or []
    action = data.get("action") or ""

    if bstat in ("human", "limit", "dead", "blocked") and not heal.get("healed"):
        _log(agent, "휴먼", "실행 전 상태=%s / %s" % (bstat, bnote[:90]))
        print("휴먼")
        return 0

    if held:
        _log(agent, "일함", "쥔 티켓 이어서: %s" % ", ".join(
            "%s(%s)" % (x.get("id"), (x.get("title") or "")[:30]) for x in held))
        print("일함")
        return 0

    held_after = data.get("held_after") or []
    if held_after:
        _log(agent, "일함", "새로 잡음: %s" % ", ".join(
            "%s(%s)" % (x.get("id"), (x.get("title") or "")[:30]) for x in held_after))
        print("일함")
        return 0

    if heal.get("healed"):
        _log(agent, "일함", "%s → idle 고침 뒤 재개" % heal.get("was"))
        print("일함")
        return 0

    # 아무것도 못 잡음 — 왜인지 남긴다
    if astat == "human" or "한도" in anote:
        _log(agent, "휴먼", "상태=%s / %s" % (astat, anote[:90]))
    else:
        _log(agent, "빈손", "잡을 티켓 없음 (상태=%s)" % (astat or "?"))
    print("빈손")
    return 0


if __name__ == "__main__":
    sys.exit(main())
