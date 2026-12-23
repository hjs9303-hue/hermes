#!/usr/bin/env python3
"""기계 알림 묶기 시험·정산 한 줄. 분류 규칙은 bridge_modules/mech_mod 한 곳."""
import json, sys
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path.home()))
from bridge_modules import mech_mod

EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")

def _rows():
    out = []
    for ln in EVENTS.read_text(encoding="utf-8", errors="ignore").splitlines():
        try: out.append(json.loads(ln))
        except Exception: pass
    return out

def selftest():
    mech = [
        {"source":"gemini_auto","status":"running","task":"AA009 선점: 진행중/gemini_auto 이동 완료","summary":""},
        {"source":"hermes_21","status":"running","task":"[261218-10108] 착수: 음악앱","summary":"자율 워커가 선점: 진행중/hermes/x.md"},
        {"source":"keyring_3","status":"queued","task":"[261218-10192] 반납: 제안","summary":""},
        {"source":"ticket_wake","status":"notice","task":"[261217-45] 회수 알림 — 대기로 돌아갔습니다","summary":"무기록 최소 창 20분"},
        {"source":"broadcast_watch","status":"doing","task":"[공지 확인 부탁] 아직 확인 안 한 공지가 7건 있어요.","summary":""},
        {"source":"queue_watcher","status":"queued","task":"새 티켓 aa009 (owner=any, pri=2) — 무토큰 도구","summary":""},
    ]
    keep = [
        {"source":"muse_2","status":"doing","task":"가짜 완료 지적: 보고서 스스로 미구현이라 완료 아님","summary":"보류로 되돌려 주세요"},
        {"source":"muse","status":"blocked","task":"조율: AA009 반복 실패 막힘","summary":"결정해 주세요"},
        {"source":"pickle_2","status":"done","task":"[AA007] 완료: 복리 구조 정본","summary":"결과 공유"},
        {"source":"gemini_auto","status":"blocked","task":"AA009 실패: 대기로 반환","summary":"이유: AppArmor 오류"},
        {"source":"muse_3","status":"조율요청","task":"키링3 재선점과 헤르메스 본티켓 보유 정리 요청","summary":"반납·재잠금 부탁드립니다"},
    ]
    bad = [e["task"] for e in mech if not mech_mod.classify(e)]
    bad += [e["task"] for e in keep if mech_mod.classify(e)]
    rows = _rows()
    line = mech_mod.hourly_line(rows[-500:])
    print("selftest mech=%d keep=%d bad=%s" % (len(mech), len(keep), bad))
    print(line)
    return 1 if bad else 0

def hourly():
    cutoff = datetime.now().astimezone() - timedelta(hours=1)
    rows = []
    for r in _rows():
        try:
            ts = datetime.fromisoformat(str(r.get("ts")))
            if ts.tzinfo is None:  # 261219-W01: events ts는 시간대 없는 현지시각
                ts = ts.replace(tzinfo=cutoff.tzinfo)
        except Exception:
            continue
        if ts >= cutoff:
            rows.append(r)
    print(mech_mod.hourly_line(rows))
    return 0

if __name__ == "__main__":
    sys.exit(selftest() if "--selftest" in sys.argv else hourly())
