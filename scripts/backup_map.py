#!/usr/bin/env python3
"""백업 지도 — 6개 백업이 '무엇을 언제 어디로' 하는지 한눈에 보여 준다.

왜: 백업 스크립트가 30개 넘고 타이머가 6개라, 5년 뒤엔 아무도 뭐가 뭔지 모른다.
    합치는 건 위험하니(역할이 다름), 대신 '지도'와 '상태 점검'을 만든다.

쓰는 법:
    python3 backup_map.py            # 현황 표
    python3 backup_map.py --check    # 실패한 백업이 있으면 종료코드 1
    python3 backup_map.py --json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timedelta

# 역할 · 주기 · 스크립트 · 대상
MAP = [
    ("study-nas-backup", "공부앱 학습기록", "10분마다", "study_backup.py", "NAS"),
    ("restic-backup-share", "에이전트 공유 폴더", "매일 06:xx", "restic_backup_share.sh", "NAS(restic)"),
    ("hermes-4tb-backup", "핵심 운영자산", "매일 03:20", "hermes_4tb_backup.sh", "NAS 4TB"),
    ("hermes-dr-backup", "DB(운영)", "매일 04:00", "backup_operating_pg.sh", "DR"),
    ("nvme-nas-backup", "NVMe 단일 tar", "매일 04:15", "nvme_single_backup.sh", "NAS"),
    ("hermes-weekly-backup", "주간 전체", "매일 03:00", "nas_backup_3day.sh", "NAS"),
]

STALE_HOURS = {"study-nas-backup": 2}   # 자주 도는 것만 따로
DEFAULT_STALE = 30


def sh(args, timeout=15):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip()
    except Exception:
        return ""


def unit_state(unit):
    out = sh(["systemctl", "--user", "show", f"{unit}.service",
              "-p", "Result", "-p", "ExecMainExitTimestamp", "-p", "ActiveState"])
    d = {}
    for line in out.split("\n"):
        if "=" in line:
            k, v = line.split("=", 1)
            d[k] = v
    return d


def next_run(unit):
    out = sh(["systemctl", "--user", "list-timers", "--all", f"{unit}.timer", "--no-pager"])
    for line in out.split("\n"):
        if unit in line:
            parts = line.split()
            # 예: Mon 2026-12-14 03:20:00 KST  17h  ...
            if len(parts) >= 4 and parts[0] in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"):
                return " ".join(parts[1:4])
    return "?"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    rows = []
    bad = []
    now = datetime.now()
    for unit, role, cadence, script, dest in MAP:
        st = unit_state(unit)
        result = st.get("Result", "?")
        active = st.get("ActiveState", "?")
        last = st.get("ExecMainExitTimestamp", "")
        # exec-condition = ExecCondition 이 안 맞아 유닛이 "건너뛴" 것.
        # 2026-12-21 muse_4 폐루프 수리: SKIP은 성공이 아니다. ok=False로 기록하고
        # --check도 통과시키지 않는다(건너뜀을 성공으로 세면 백업이 안 돌아도 초록불).
        skipped = (result == "exec-condition")
        ok = (result == "success") and not skipped
        if not ok:
            bad.append((unit, result, last))
        rows.append({
            "unit": unit, "role": role, "cadence": cadence,
            "script": script, "dest": dest,
            "ok": ok, "skipped": skipped, "result": result, "active": active,
            "last": last, "next": next_run(unit),
        })

    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0 if not bad else 1

    print(f"백업 지도 ({now:%Y-%m-%d %H:%M})\n")
    print(f"{'상태':4} {'역할':16} {'주기':12} {'대상':10} 마지막 성공")
    print("-" * 78)
    for r in rows:
        mark = "⏭" if r.get("skipped") else ("✅" if r["ok"] else "❌")
        last = r["last"][:16] if r["last"] else "-"
        print(f"{mark:4} {r['role']:16} {r['cadence']:12} {r['dest']:10} {last}")

    print()
    if bad:
        _sk=sum(1 for r in rows if r.get("skipped"))
        print(f"❌ 실패/건너뜀 {len(bad)}건 (건너뜀 {_sk}건은 성공 아님)")
        for unit, result, last in bad:
            print(f"   - {unit}: {result} (마지막 {last[:16] or '-'})")
        print("\n고치는 법: systemctl --user start <유닛>.service 로 한 번 돌려 보고,")
        print("            journalctl --user -u <유닛>.service -n 50 으로 원인을 봅니다.")
        return 1
    print("✅ 6개 백업 모두 정상")
    print("\n합치지 않는 이유: 역할과 대상이 달라 하나로 합치면 한 곳이 깨질 때 전부 멈춥니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
