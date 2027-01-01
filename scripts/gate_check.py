#!/usr/bin/env python3
"""빈손 회차 0토큰 게이트 — 일감이 있거나, 스스로 찾을 때가 됐을 때만 keyring_2 를 깨운다.

매 15분 systemd 타이머로 돈다. 조건:
  ① 잡고 있는 티켓이 있다(진행중/keyring_2/*.md · 리스 유효)   → 깨움(이어서 하라고)
  ①-b 진행중 파일은 있는데 리스가 만료됐다                     → 깨움(반납·재확인)
  ② self_take --dry-run 에 잡을 후보가 있다                    → 깨움
  ③ 0토큰 품질검사가 FAIL 이다(6시간에 한 번)                  → 깨움(스스로 원인 찾아 고치라고)
  ④ 위가 다 없어도 마지막 자율점검에서 AUTONOMY_EVERY 지났다    → 깨움(스스로 문제 찾기)
아니면 조용히 끝(알림 0 → 토큰 0).
같은 상태로 60분 안에 두 번 깨우지 않는다(스팸 방지).
롤백: KR2_GATE_AUTONOMY_V1=0 이면 ③④ 를 끄고 예전(①②만) 동작.
"""
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import time

H = os.path.expanduser("~/.hermes")
STATE = os.environ.get("KR2_GATE_STATE") or os.path.join(H, "state/kr2_gate_state.json")
NOTIFY = os.environ.get("KR2_GATE_NOTIFY") or os.path.join(H, "scripts/notify_ev.py")
SELF_TAKE = os.path.join(H, "scripts/self_take.py")
MINE = os.environ.get("KR2_GATE_MINE") or os.path.join(H, "local_queue/백로그_큐/진행중/keyring_2")
QG = os.environ.get("KR2_GATE_QG") or os.path.join(H, "state/quality_gate_last.json")
COOLDOWN = 3600
CAND_CD_V1 = os.environ.get("KR2_GATE_CAND_CD_V1", "1") != "0"   # cand(후보 있음)는 문구가 달라도 같은 상태로 쿨다운
AUTONOMY_V1 = os.environ.get("KR2_GATE_AUTONOMY_V1", "1") != "0"
AUTONOMY_EVERY = int(os.environ.get("KR2_GATE_AUTONOMY_EVERY", "14400"))  # 4시간
AUTONOMY_HOURS = (7, 21)   # 07:00~21:59 에만 자율점검 깨움
QG_COOLDOWN = 21600        # 같은 품질검사 FAIL 로는 6시간에 한 번만


def load():
    try:
        return json.load(open(STATE))
    except Exception:
        return {}


def save(d):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(d, open(STATE, "w"))


def _lease_until(path):
    """진행중 티켓 머리말의 lease_until 을 epoch 로. 없으면 None."""
    try:
        head = open(path, encoding="utf-8", errors="replace").read(3000)
    except Exception:
        return None
    m = re.search(r"^lease_until:\s*[\"']?([0-9T:+.\-]+)", head, re.M)
    if not m:
        return None
    try:
        return datetime.datetime.fromisoformat(m.group(1)).timestamp()
    except Exception:
        return None


def _quality_fail():
    """0토큰 품질검사 결과가 FAIL 이면 짧은 요약 한 줄."""
    try:
        d = json.load(open(QG, encoding="utf-8"))
    except Exception:
        return ""
    if str(d.get("verdict") or "").upper() != "FAIL":
        return ""
    fails = ((d.get("stage1_hard_fail") or {}).get("fails") or [])
    warn = ((d.get("stage2_global_warn") or {}).get("count") or 0)
    s = "품질검사 FAIL"
    if fails:
        s += "(%s)" % ",".join(str(x) for x in fails)
    if warn:
        s += " 경고%d" % int(warn)
    return s


def _leads():
    """자율 점검 깨우기에 붙일 구체 단서 — 기존 상태 파일만 읽는다(새 저장소 없음)."""
    out = []
    try:
        d = json.load(open(QG, encoding="utf-8"))
        lay = d.get("layers") or {}
        bad = [k.split("_")[0] for k, v in lay.items()
               if str((v or {}).get("status") or "").lower() in ("warn", "fail")]
        if bad:
            out.append("품질 층 " + ",".join(bad[:5]))
        m = d.get("metrics") or {}
        if m.get("scripts"):
            out.append("scripts=%s" % m.get("scripts"))
    except Exception:
        pass
    return (" · 단서: " + " / ".join(out)) if out else ""


def main():
    now = time.time()
    st = load()
    doing = sorted(glob.glob(os.path.join(MINE, "*.md")))
    held, stale = [], []
    for p in doing:
        lu = _lease_until(p)
        (stale if (lu is not None and lu < now) else held).append(p)
    reason = ""
    kind = ""
    if held:
        reason = "진행중 %d건: %s" % (len(held), os.path.basename(held[0])[:60])
        kind = "doing"
    elif stale:
        reason = "리스 만료 %d건: %s — 반납할지 다시 잡을지 정해 주세요" % (
            len(stale), os.path.basename(stale[0])[:60])
        kind = "stale"
    else:
        try:
            r = subprocess.run([sys.executable, SELF_TAKE, "--who", "keyring_2", "--dry-run"],
                               capture_output=True, text=True, timeout=60)
            out = (r.stdout or "") + (r.stderr or "")
        except Exception as e:
            out = ""
            print("self_take err", e)
        if "[빈 큐]" not in out and out.strip():
            first = [l for l in out.splitlines() if l.strip()][:2]
            reason = "후보 있음: " + " / ".join(l.strip()[:70] for l in first)
            kind = "cand"
    if not reason and AUTONOMY_V1:
        qg = _quality_fail()
        if qg and now - float(st.get("last_qg_notify", 0)) >= QG_COOLDOWN:
            reason = ("%s — 티켓을 기다리지 말고 원인을 찾아 고칠 수 있는 것부터 직접 고치세요 "
                      "(0토큰 검사 결과 %s)" % (qg, time.strftime("%H:%M", time.localtime())))
            kind = "qg"
        elif (AUTONOMY_HOURS[0] <= time.localtime(now).tm_hour <= AUTONOMY_HOURS[1]
              and now - float(st.get("last_auto_check", 0)) >= AUTONOMY_EVERY):
            reason = ("자율 점검 차례 — 잡을 티켓 없음. 기존 부품·과거 해결을 먼저 찾아 "
                      "스스로 문제를 골라 조사·분류·수정하세요" + _leads())
            kind = "auto"
    if not reason:
        print("IDLE — 깨우지 않음")
        return 0
    if CAND_CD_V1 and kind == "cand":
        # 후보 알림은 문구·건수가 매번 달라도 후보 알림 자체 시각으로 쿨다운(다른 종류 알림이 끼어도 유지)
        same_state = True
        last_t = float(st.get("last_cand_notify", 0) or 0)
    else:
        same_state = (st.get("last_reason") == reason[:200])
        last_t = float(st.get("last_notify", 0) or 0)
    if kind in ("doing", "stale", "cand") and now - last_t < COOLDOWN and same_state:
        print("SAME_STATE_COOLDOWN —", reason[:120])
        return 0
    r = subprocess.run([sys.executable, NOTIFY, "note", "keyring_2", "일감 있음 — " + reason[:400],
                        "--source", "gate_check"], capture_output=True, text=True)
    ok = (r.returncode == 0)
    print("WAKE", ok, kind, reason[:200], (r.stdout or "")[-120:])
    if ok:
        st["last_notify"] = now
        st["last_reason"] = reason[:200]
        st["last_kind"] = kind
        if kind == "cand":
            st["last_cand_notify"] = now
        if kind == "qg":
            st["last_qg_notify"] = now
        if kind in ("auto", "qg"):
            st["last_auto_check"] = now
        save(st)
    return 0


if __name__ == "__main__":
    sys.exit(main())
