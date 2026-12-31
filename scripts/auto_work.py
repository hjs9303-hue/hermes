#!/usr/bin/env python3
"""자동화 모드 — 한 번 부르면 '일이 끊기지 않는' 한 바퀴를 돈다.

2026-12-14 지우님 지시(티켓 261214-105):
  "묻지 않고 대기 일을 자동으로 가져가 처리하고 결과만 보고해요.
   빈손 담당자는 바로 다음 일을 가져가고, 기록이 끊기면 풀어 이어받고,
   완료는 증거가 있어야 닫혀요."

이 스크립트는 그 네 가지를 한 진입점으로 묶는다. 새 규칙을 만들지 않고,
이미 있는 부품을 순서대로 부른다.
  ① 상태 자가치유 — 내가 human/limit 로 굳어 있으면 idle 로 되돌린다
     (state_heal.py 가 하는 일 중 '내 것'만)
  ② 쥔 티켓 확인 — 진행중/<내이름>/ 에 티켓이 있으면 그대로 이어서 한다
  ③ 빈손이면 바로 다음 일 — hq_do.py 잡기 (1인1티켓·파일락·밀기 확인 포함)
  ④ 결과만 보고 — 사람에게 묻지 않는다. 무엇을 잡았는지만 JSON 으로 돌려준다

쓰는 법
  python3 ~/.hermes/scripts/auto_work.py --agent keyring_2            # 보기만
  python3 ~/.hermes/scripts/auto_work.py --agent keyring_2 --apply    # 실제로 잡기
  python3 ~/.hermes/scripts/auto_work.py --agent keyring_2 --apply --json

완료는 이 스크립트가 하지 않는다. 완료는 증거가 있어야 닫히므로
hq_do.py 완료 … --apply 로 따로 부른다(게이트가 증거를 요구한다).
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
SCRIPTS = os.path.expanduser("~/.hermes/scripts")
Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
WS = os.path.expanduser("~/.hermes/worker_status")

# 사람이 일부러 잠근 표시 — 건드리지 않는다 (state_heal.py 와 같은 기준)
HARD_LOCK_WORDS = ("한도", "지시", "초기화", "사람이 처리", "사람이 풀")


def now_iso():
    return datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def sh(cmd, timeout=90):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, "  (실행 실패: %s)" % str(e)[:80]


def status_path(agent):
    return os.path.join(WS, agent + ".json")


def read_status(agent):
    p = status_path(agent)
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def heal_own_status(agent, apply):
    """내가 soft 휴먼이면 idle 로 되돌린다. hard lock 은 그대로 둔다."""
    st = read_status(agent)
    cur = (st.get("status") or "").lower()
    note = (st.get("note") or "")
    if cur not in ("human", "limit", "dead", "blocked"):
        return None
    blob = (cur + " " + note)
    if any(w in blob for w in HARD_LOCK_WORDS):
        return {"healed": False, "why": "사람이 잠근 상태(한도·지시) — 건드리지 않음", "was": cur}
    if not apply:
        return {"healed": False, "why": "미리보기(--apply 없음)", "was": cur}
    st.update({"status": "idle", "ticket": None, "updated_at": now_iso(),
               "note": "auto_work: %s → idle (활동 재개)" % cur})
    try:
        os.makedirs(WS, exist_ok=True)
        with open(status_path(agent), "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)
        return {"healed": True, "was": cur}
    except Exception as e:
        return {"healed": False, "why": "상태 파일 쓰기 실패: %s" % str(e)[:60], "was": cur}


def _wp40_held(agent):
    """261229 AUTO_WORK_HELD_WP40_V1: 진행중/ 루트 선점(WORKER_POOL_40)도 내가 쥔 티켓으로 센다.

    WP40 모드(qb_claim `_wp40_on`)에서는 claim 이 진행중/<누구>/ 가 아니라 진행중/<파일>.md 로 간다.
    예전 held_tickets 는 진행중/<누구>/*.md 만 봐서, auto_work 가 막 선점한 티켓을 못 보고
    '빈손 잡을 티켓 없음'으로 오보고했다(무기록 선점 반복의 한 원인). 롤백: AUTO_WORK_HELD_WP40_V1=0.
    """
    if os.getenv("AUTO_WORK_HELD_WP40_V1", "1").strip() == "0":
        return []
    out = []
    a_low = str(agent or "").strip().lower()
    if not a_low:
        return out
    for p in glob.glob(os.path.join(Q, "진행중", "*.md")):
        b = os.path.basename(p)
        if ".bak" in b or b.startswith("."):
            continue
        try:
            head = open(p, encoding="utf-8", errors="replace").read(2500)
        except OSError:
            continue
        _mine = False
        for _k in ("leased_by", "claimed_by"):
            _mm = re.search(r"(?m)^" + _k + r":\s*\"?([^\"\n]+)\"?", head)
            if _mm and _mm.group(1).strip().strip('"').strip().lower() == a_low:
                _mine = True
                break
        if not _mine:
            continue
        m = re.search(r"(?m)^id:\s*\"?([^\"\n]+)\"?", head)
        t = re.search(r"(?m)^title:\s*\"?([^\"\n]+)\"?", head)
        out.append({"id": (m.group(1).strip() if m else b.split("_")[0]),
                    "file": b,
                    "title": (t.group(1).strip() if t else b)})
    return out


def held_tickets(agent):
    """진행중/<내이름>/ 아래에서 내가 쥔 티켓(owner 가 나 또는 any)을 센다."""
    out = []
    for p in glob.glob(os.path.join(Q, "진행중", agent, "*.md")):
        b = os.path.basename(p)
        if ".bak" in b or b.startswith("."):
            continue
        try:
            head = open(p, encoding="utf-8", errors="replace").read(1500)
        except OSError:
            continue
        m = re.search(r"(?m)^id:\s*\"?([^\"\n]+)\"?", head)
        t = re.search(r"(?m)^title:\s*\"?([^\"\n]+)\"?", head)
        out.append({"id": (m.group(1).strip() if m else b.split("_")[0]),
                    "file": b,
                    "title": (t.group(1).strip() if t else b)})
    try:
        _seen = {str(x.get("file")) for x in out}
        for _x in _wp40_held(agent):
            if str(_x.get("file")) not in _seen:
                out.append(_x)
                _seen.add(str(_x.get("file")))
    except Exception:
        pass
    return out


def _verdict_gate_block(agent):
    """261229 AUTO_WORK_VERDICT_GATE_V1: auto_assign 하드 게이트와 같은 기준(worker_verdict.assignable).

    무신호·휴먼·수거대상 판정인 워커는 깨워도 빈손/무기록 선점만 남기므로 새 티켓을 잡지 않는다.
    롤백: AUTO_WORK_VERDICT_GATE_V1=0.
    """
    if os.getenv("AUTO_WORK_VERDICT_GATE_V1", "1").strip() == "0":
        return ""
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import worker_verdict as _wv
        _v = _wv.judge(agent)
        if _v.get("assignable"):
            return ""
        return "worker_verdict=%s(assignable=False) — 배정 제외" % (_v.get("state") or "?")
    except Exception:
        return ""


def queue_counts():
    def n(sub):
        pat = os.path.join(Q, sub, "**", "*.md") if sub == "보류" else os.path.join(Q, sub, "*.md")
        return len([p for p in glob.glob(pat, recursive=(sub == "보류"))
                    if ".bak" not in os.path.basename(p)])
    return {"대기": n("대기"),
            "진행중": len([p for p in glob.glob(os.path.join(Q, "진행중", "**", "*.md"), recursive=True)
                        if ".bak" not in os.path.basename(p)]),
            "보류": n("보류")}


def _clip_take_output(out, limit=1200):
    """261227 AUTO_WORK_KEEP_HEAD_V1: 긴 출력은 앞(초반 안내·Top3)과 뒤를 함께 보존.
    2*limit 초과일 때만 자르고 가운데는 생략 표시. 롤백: AUTO_WORK_KEEP_HEAD_V1=0 → 옛 동작(out[-limit:])."""
    out = (out or "").strip()
    if os.getenv("AUTO_WORK_KEEP_HEAD_V1", "1").strip() == "0":
        return out[-limit:]
    if len(out) > limit * 2:
        return out[:limit] + "\n...(생략)...\n" + out[-limit:]
    return out


def take_next(agent, apply):
    """hq_do.py 잡기 를 부른다. 잡기 하나로 밀기 확인·1인1티켓·파일락이 함께 걸린다."""
    if os.getenv("ASTRA_SUBTRACT_CPU_V1", "1") != "0":
        cmd = ["python3", os.path.join(SCRIPTS, "hq_do.py"), "잡기", "--who", agent]
        if apply:
            cmd.append("--apply")
    else:
        cmd = ["bash", "-lc", "python3 %s/hq_do.py 잡기 --who %s%s"
               % (SCRIPTS, agent, " --apply" if apply else "")]
    rc, out = sh(cmd, timeout=120)
    out = out.strip()
    # 미리보기일 때는 '후보가 있다'와 '정말 없어서 못 잡았다'를 갈라야 한다.
    has_candidate = bool(re.search(r"1순위는\s*\[", out)) or ("받았습니다" in out)
    return {"rc": rc, "applied": apply, "has_candidate": has_candidate, "out": _clip_take_output(out)}



def data_core_prework_hint(ticket_id):
    """Post-claim metadata only. Never treats lookup as consumed/complete."""
    if os.getenv("AUTO_WORK_DATA_CORE_V1", "0") != "1":
        return ""
    tid=str(ticket_id or "").strip()
    if not re.fullmatch(r"[0-9]{6}-[A-Za-z0-9가-힣_-]{1,80}",tid):
        return ""
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0,SCRIPTS)
        from zr_modules import core_kit
        obj=core_kit.data_core_lookup(tid,domains=("tickets","qlog"),limit=2,deadline_ms=150)
        if obj.get("disabled"):
            return ""
        if not obj.get("ok"):
            return "[데이터코어] 조회 미확인"
        hits=obj.get("hits") or []
        incomplete=any(v in ("deadline","unavailable") for v in (obj.get("sources") or {}).values())
        if not hits:
            return "[데이터코어] 조회 일부 미확인" if incomplete else "[데이터코어] 관련 기록 없음 (재조사 판단 별도)"
        values=["%s/%s"%(x.get("id"),x.get("status")) for x in hits[:3]]
        return "[데이터코어] "+ " · ".join(values)+(" · 일부 소스 미확인" if incomplete else "")+" (조회 후보, 실제 재사용·실증 완료 미판정)"
    except Exception:
        return "[데이터코어] 조회 미확인"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    me = a.agent

    # 261225-P1-HIVE-PEER-WATCHDOG: 주기 시작 훅 — team_bus inbox 미응답 ask 0토큰 응답 + 메트릭 참조
    if a.apply:
        try:
            if SCRIPTS not in sys.path:
                sys.path.insert(0, SCRIPTS)
            from zr_modules import hive_peer_watchdog as _hpw
            _hpw.worker_cycle_hook(me)
        except Exception:
            pass

    result = {"agent": me, "at": now_iso(), "applied": a.apply}
    result["heal"] = heal_own_status(me, a.apply)
    held = held_tickets(me)
    result["held"] = held
    result["queue_before"] = queue_counts()
    can_claim = False
    reuse_snapshot = os.getenv("ASTRA_SUBTRACT_CPU_V1", "1") != "0"

    if held:
        result["action"] = "이어서 처리"
        result["note"] = "쥔 티켓이 있어 새로 잡지 않는다(1인 1티켓)"
    else:
        _vgb = _verdict_gate_block(me) if a.apply else ""
        if _vgb:
            result["take"] = {"rc": 0, "applied": a.apply, "has_candidate": False, "out": _vgb}
            result["held_after"] = []
            result["action"] = "배정 제외 — " + _vgb
        else:
            result["take"] = take_next(me, a.apply)
            can_claim = a.apply
            result["held_after"] = held_tickets(me) if can_claim or not reuse_snapshot else held
            if result["held_after"]:
                result["action"] = "다음 일 잡음"
            elif a.apply:
                result["action"] = "빈손(지금 내가 가져갈 수 있는 일 없음)"
            elif result["take"].get("has_candidate"):
                result["action"] = "다음 일 후보 있음(미리보기 — --apply 로 실제로 잡는다)"
            else:
                result["action"] = "빈손(지금 내가 가져갈 수 있는 일 없음)"

    # 실제 선점 경로를 호출한 경우에는 실패 응답이어도 새 상태를 읽는다.
    result["queue_after"] = queue_counts() if can_claim or not reuse_snapshot else result["queue_before"]

    # 261225-P1-ALL-WORKERS-RAIL: claim 직후 입구 처방(find_part 상위 3개 + 완료 5줄 템플릿)
    try:
        _h_now = held or result.get("held_after") or []
        _p_file = os.path.join(Q, "진행중", me, _h_now[0]["file"]) if _h_now else None
        if _p_file and os.path.exists(_p_file):
            if SCRIPTS not in sys.path:
                sys.path.insert(0, SCRIPTS)
            from zr_modules import workers_rail as _wr_aw
            _txt_aw = open(_p_file, encoding="utf-8", errors="replace").read()
            _presc_aw = _wr_aw.claim_prescription(_txt_aw, ticket_id=_h_now[0].get("id", ""), who=me, path=_p_file)
            if _presc_aw:
                result["prescription"] = _presc_aw
            if a.apply:
                _dc_hint=data_core_prework_hint(_h_now[0].get("id",""))
                if _dc_hint:
                    result["prescription"] = (result.get("prescription","")+"\n"+_dc_hint).strip()

    except Exception:
        pass

    if a.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print("### 자동화 모드 · %s  (%s)" % (me, "실행" if a.apply else "미리보기"))
        h = result["heal"]
        if h:
            print("  상태: %s" % (("고침 %s → idle" % h.get("was")) if h.get("healed")
                                else "그대로 (%s)" % h.get("why")))
        if held:
            print("  쥔 티켓: %s — 이어서 처리" % ", ".join("%s(%s)" % (x["id"], x["title"]) for x in held))
        else:
            print("  쥔 티켓: 없음 → 다음 일 확인")
            print("  " + result["take"]["out"].replace("\n", "\n  "))
        q = result["queue_after"]
        print("  큐: 대기 %d · 진행중 %d · 보류 %d" % (q["대기"], q["진행중"], q["보류"]))
        print("  → %s" % result["action"])
        if result.get("prescription"):
            print("  " + str(result["prescription"]).replace("\n", "\n  "))
    return 0


if __name__ == "__main__":
    sys.exit(main())
