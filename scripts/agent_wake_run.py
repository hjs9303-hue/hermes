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
import signal
import subprocess
import sys
import time

SCRIPTS = os.path.expanduser("~/.hermes/scripts")
LOG = os.path.expanduser("~/.hermes/state/agent_wake_result.log")


def _graceful_term(signum, frame):
    """261225-P1-QUEUE-TRANSITION-LOOP-FIX: system_resource_monitor 회로차단기의
    pkill(SIGTERM)에 정상 종료(exit 0)로 답한다. 예전에는 signal 로 죽어
    agent-wake@<agent>.service 가 'Failed with result signal' 로 쌓였다.
    WAKE_TERM_GRACE_V1=0 이면 롤백(기본 동작)."""
    try:
        _log(os.environ.get("HERMES_AGENT_NAME") or "?", "종료요청",
             "signal=%s — 정상 종료" % signum)
    except Exception:
        pass
    print("종료신호 수신 — 정상 종료", flush=True)
    raise SystemExit(0)


def _install_term_handler():
    if os.environ.get("WAKE_TERM_GRACE_V1", "1") == "0":
        return False
    try:
        signal.signal(signal.SIGTERM, _graceful_term)
        signal.signal(signal.SIGINT, _graceful_term)
        return True
    except Exception:
        return False


def _status_of(agent):
    p = os.path.expanduser("~/.hermes/worker_status/%s.json" % agent)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _confirm_real_ack(agent, verdict, pid=0):
    """261226-224: 실제 입력 주입/실행 증거(auto_work 실행 결과)가 있을 때만 ACK를 갱신한다."""
    eid = os.environ.get("HERMES_WAKE_EID", "").strip()
    if not eid or os.environ.get("WAKE_REAL_ACK_V1", "1") == "0":
        return
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import team_bus as _tb
        _tb.auto_ack(agent, eid, note="real_exec:%s:pid=%s" % (verdict, pid), source="agent_wake_run")
        try:
            _tb.set_msg_state(agent, eid, "실행", verdict=verdict, pid=pid, real_ack=True)
        except Exception:
            pass
    except Exception:
        pass
    try:
        from zr_modules import nerve_bus as _nb
        if _nb.enabled():
            _nb.emit("WAKE_REAL_ACK", source="agent_wake_run", target=agent, worker=agent,
                     payload={"eid": eid, "verdict": verdict, "pid": pid}, dedupe=False)
    except Exception:
        pass


def _log(agent, verdict, detail):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write("%s\t%s\t%s\t%s\n" % (
                time.strftime("%Y-%m-%dT%H:%M:%S%z"), agent, verdict,
                str(detail).replace("\t", " ").replace("\n", " ")[:220]))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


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
    os.environ.setdefault("HERMES_AGENT_NAME", agent)
    _install_term_handler()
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
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)

    # 1) 실행 전 상태 — 휴먼(하드락)인지 먼저 본다
    before = _status_of(agent)
    bstat = (before.get("status") or "").lower()
    bnote = before.get("note") or ""

    # 261225-P1-QUEUE-TRANSITION-LOOP-FIX: subprocess.run 대신 Popen+communicate 로
    # 타임아웃(1100초)을 정상 종료로 처리하고, SIGTERM 정상 종료 때는 자식도 정리한다.
    _cmd = [sys.executable, os.path.join(SCRIPTS, "auto_work.py"),
            "--agent", agent, "--apply", "--json"]
    _env = dict(os.environ, HERMES_AGENT_NAME=agent)
    _p = subprocess.Popen(_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, env=_env)
    try:
        _out, _err = _p.communicate(timeout=1100)
    except subprocess.TimeoutExpired:
        try:
            _p.terminate()
            _p.wait(timeout=10)
        except Exception:
            try:
                _p.kill()
            except Exception:
                pass
        _log(agent, "타임아웃", "auto_work 1100초 초과 — 정상 종료")
        print("타임아웃")
        return 0
    except SystemExit:
        # 회로차단기 SIGTERM 등: 자식도 같이 정리하고 정상 종료(0)로 넘긴다
        try:
            _p.terminate()
            _p.wait(timeout=10)
        except Exception:
            try:
                _p.kill()
            except Exception:
                pass
        raise
    r_rc = _p.returncode
    r_stdout = _out or ""
    r_stderr = _err or ""
    raw = r_stdout.strip()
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
        _log(agent, "판정불가", "auto_work 출력 파싱 실패 rc=%d %s" % (r_rc, r_stderr[:120]))
        print("판정불가")
        return 0

    heal = data.get("heal") or {}
    held = data.get("held") or []
    action = data.get("action") or ""

    if bstat in ("human", "limit", "dead", "blocked") and not heal.get("healed"):
        _log(agent, "휴먼", "실행 전 상태=%s / %s" % (bstat, bnote[:90]))
        _confirm_real_ack(agent, "휴먼", pid=_p.pid)
        print("휴먼")
        return 0

    if held:
        _log(agent, "일함", "쥔 티켓 이어서: %s" % ", ".join(
            "%s(%s)" % (x.get("id"), (x.get("title") or "")[:30]) for x in held))
        _confirm_real_ack(agent, "일함", pid=_p.pid)
        print("일함")
        return 0

    held_after = data.get("held_after") or []
    if held_after:
        _log(agent, "일함", "새로 잡음: %s" % ", ".join(
            "%s(%s)" % (x.get("id"), (x.get("title") or "")[:30]) for x in held_after))
        _confirm_real_ack(agent, "일함", pid=_p.pid)
        print("일함")
        return 0

    if heal.get("healed"):
        _log(agent, "일함", "%s → idle 고침 뒤 재개" % heal.get("was"))
        _confirm_real_ack(agent, "일함", pid=_p.pid)
        print("일함")
        return 0

    # 아무것도 못 잡음 — 왜인지 남긴다
    if astat == "human" or "한도" in anote:
        _log(agent, "휴먼", "상태=%s / %s" % (astat, anote[:90]))
        _confirm_real_ack(agent, "휴먼", pid=_p.pid)
    else:
        _log(agent, "빈손", "잡을 티켓 없음 (상태=%s)" % (astat or "?"))
        _confirm_real_ack(agent, "빈손", pid=_p.pid)
    print("빈손")
    return 0


if __name__ == "__main__":
    sys.exit(main())
