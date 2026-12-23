#!/usr/bin/env python3
"""매 1시간(60분마다 1회) 0토큰 정산 스냅샷 기록 + 총괄팀 전원 소통버스 자동 소집."""
import datetime
import os
import json, re, subprocess
import time
from pathlib import Path

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import sys as _sys
    _args = _sys.argv[1:]
    _usage = "사용법: hourly_closeout_bus.py  (무인자만 시간별 정산 소집 실행)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=_sys.stderr); raise SystemExit(2)

STATE_F = Path.home() / ".hermes/state/hourly_closeout_last.txt"
NOW = datetime.datetime.now()
HOUR_KEY = NOW.strftime("%Y-%m-%d-%H")

if STATE_F.exists() and STATE_F.read_text(encoding="utf-8").strip() == HOUR_KEY:
    print(f"SKIP_ALREADY_RUN_{HOUR_KEY}")
    raise SystemExit(0)

STATE_F.parent.mkdir(parents=True, exist_ok=True)
STATE_F.write_text(HOUR_KEY, encoding="utf-8")

# 0. 대화록 자동기록 (오늘 티켓 완료·시작을 각 에이전트 대화록에 덧붙임, 261218)
try:
    _al = subprocess.run(["python3", str(Path.home() / ".hermes/scripts/dialogue_autolog.py")],
                         capture_output=True, text=True, timeout=40)
    if _al.stdout.strip():
        print(_al.stdout.strip().splitlines()[0])
except Exception as _e:
    print("autolog skip", _e)

# 1. 0토큰 스냅샷 실행
snap_out = subprocess.check_output(
    ["python3", str(Path.home() / ".hermes/scripts/hourly_closeout_snapshot.py")],
    text=True,
    timeout=30,
).strip()
first_line = snap_out.splitlines()[0] if snap_out else "현황 확인 불가"

# 2. 공유 정산 문서에 시간별 자동 초안 블록 추가 (이미 같은 시 있으면 스킵)
doc_path = Path(f"/mnt/nas_10tb/hermes/04_에이전트_협업/공유/시간별_마감회의_{NOW.strftime('%Y-%m-%d')}.md")
title = f"# {NOW.day}일 {NOW.hour}시 정산입니다"
existing = doc_path.read_text(encoding="utf-8") if doc_path.exists() else ""
if title not in existing:
    # 대화록 결정 섹션을 스냅샷 출력에서 뽑는다 (지우님 2026-12-18 21:44)
    _dlg = []
    _in = False
    for _ln in snap_out.splitlines():
        if _ln.startswith("--- 대화록"):
            _in = True
            _dlg.append(_ln)
            continue
        if _in and _ln.startswith("--- "):
            break
        if _in and _ln.strip():
            _dlg.append(_ln)
    _dlg_txt = "\n".join(_dlg).strip()
    # AA054: 정산 첫 줄은 시험·앱 실제 전진부터 (구조 숫자보다 본업 먼저)
    _core_kw = ("공부", "시험", "음악앱", "교번앱", "투자앱", "업무앱", "뉴스앱", "대시보드", "협업관제")
    _core = [x.strip(" -[]") for x in _dlg if "완료" in x and any(k in x for k in _core_kw)]
    _core_line = " · ".join(_core[:3]) if _core else "이번 시간 본업(시험·앱) 완료 기록 없음"
    block = f"\n\n{title}\n\n- **본업 전진(시험·앱)**: {_core_line}\n- **자동 정산 스냅샷({NOW.strftime('%H:%M')})**: {first_line}\n"
    # 2026-12-18 사용자 승인: 기계 알림은 대화에서 빼고 정산 한 줄로 묶는다.
    try:
        _mech = subprocess.check_output(
            ["python3", str(Path.home() / ".hermes/scripts/mech_event_bundle.py"), "--hourly-line"],
            text=True, timeout=20).strip()
        if _mech:
            block += "- **기계 알림 묶음**: " + _mech + "\n"
    except Exception:
        pass
    if _dlg_txt:
        block += _dlg_txt + "\n"
    block += "- **총괄팀·지원팀 의견/복리 개선**: (소통버스 회의 반영 대기)\n"
    doc_path.write_text(existing + block, encoding="utf-8")

# 3. 총괄팀 전원(뮤즈1·뮤즈2·제미나이·피클1·피클2) + 실행/지원팀 소통버스 소집
bus = Path.home() / ".hermes/scripts/team_bus.py"
_dlg_n = len([x for x in snap_out.splitlines() if x.startswith("--- 대화록")])
_dlg_head = [x for x in snap_out.splitlines() if x.startswith("--- 대화록")]
_dlg_sum = _dlg_head[0] if _dlg_head else ""
msg = f"[{NOW.day}일 {NOW.hour}시 정산 소집] {first_line} | {_dlg_sum} | 총괄팀 전원은 6항목(작업·조율·성과·고친점·고칠점·복리개선) 점검 및 중복 없는 개선 1건 발굴 바랍니다."
for target in ("all", "muse", "muse_2", "gemini_agent", "pickle"):
    subprocess.run(["python3", str(bus), "publish", target, msg], check=False, timeout=60)

print(f"HOURLY_CLOSEOUT_TRIGGERED_{HOUR_KEY}")

# AUTO_PROMOTE_PROP: 261219-289 (keyring_2 2026-12-19) — 제안함 자동투입은 auto_approve_proposals.py 단일 출구로 통합.
# 예전엔 이 블록이 제안함 원본을 그대로 둔 채 [제안자동투입] 복사 티켓만 만들어 같은 제안이 여러 장으로 쌓였다.
try:
    _aa = subprocess.run(["python3", str(Path.home() / ".hermes/scripts/auto_approve_proposals.py")],
                         capture_output=True, text=True, timeout=60)
    if _aa.returncode == 0 and _aa.stdout.strip():
        try:
            _j = json.loads(_aa.stdout)
            _n = len(_j.get("approved") or [])
            _m = _j.get("msg") or ""
            print(f"AUTO_APPROVE_PROP approved={_n} {_m[:120]}")
        except Exception:
            print("AUTO_APPROVE_PROP ran")
    else:
        print("AUTO_APPROVE_PROP rc=%s %s" % (_aa.returncode, (_aa.stderr or "").strip()[-160:]))
except Exception as _e:
    print("auto_approve skip", _e)

# PROPOSAL_DEDUP_CLOSER: 261219-289 — 완료/에 이미 반영된 제안·제안함 중복을 자동 마감(0토큰)
try:
    _dc = subprocess.run(["python3", str(Path.home() / ".hermes/scripts/proposal_dedup_closer.py"), "--apply"],
                         capture_output=True, text=True, timeout=40)
    print("PROPOSAL_DEDUP_CLOSER", (_dc.stdout or "").strip()[-80:])
except Exception as _e:
    print("dedup_closer skip", _e)
